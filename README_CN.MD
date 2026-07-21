# sd-webui-prompt-all-in-one v2

[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-green)]()

Stable Diffusion 提示词（Prompt）编辑与管理工具。支持**独立运行**和 **ComfyUI 插件**两种模式。

> Fork from [Physton/sd-webui-prompt-all-in-one](https://github.com/Physton/sd-webui-prompt-all-in-one) with major AI-assisted enhancements.

---

## ✨ 功能

- 📝 **标签式提示词编辑器** — 14万+ Danbooru 标签，中英文自动补全
- 🎲 **随机标签抽取** — NSFW(12组) + 萝莉(11组) + 角色(19IP)，700+标签
- 🎭 **角色选择器** — 19个游戏/动漫 IP（原神/星穹铁道/FGO/碧蓝等），740+角色一键调用
- 🖼️ **视觉选择器** — 画师/角色/姿态/背景/服装，带预览图
- 🤖 **AI 提示词扩写** — DeepSeek / OpenAI 驱动
- 🔮 **图片反推标签** — WD14 模型自动分析图片生成标签
- 📦 **标签组合管理** — 保存/复用常用标签组合
- 🎨 **格式导入** — 支持 SDXL / Anima 两种格式导入到提示词

---

## 🚀 快速开始

### 环境要求

- **Python 3.10+**（必须）
- **pip**（Python 包管理器）
- 图片反推功能需要 **WD14 模型**（可选，约 1.2GB）

### 安装与启动

```bash
# 1. 克隆仓库（含子模块）
git clone --recurse-submodules https://github.com/user/sd-webui-prompt-all-in-one.git
cd sd-webui-prompt-all-in-one/sd-webui-prompt-all-in-one-app

# 2. 安装 Python 依赖
pip install -r requirements.txt

# 3. 启动应用
python app.py
```

浏览器访问 **http://localhost:17860**

> **Windows 用户**：双击 `启动.bat` 自动安装依赖并启动。

### ComfyUI 插件模式

```bash
# 克隆到 ComfyUI 的 custom_nodes 目录
cd ComfyUI/custom_nodes
git clone --recurse-submodules https://github.com/user/sd-webui-prompt-all-in-one.git
cd sd-webui-prompt-all-in-one/sd-webui-prompt-all-in-one-app
pip install -r requirements.txt
```

启动 ComfyUI 后：
- 菜单栏出现 **「🎨 提示词」** 按钮
- 工作流使用 **PromptBuilder** 节点输入提示词

> **WD14 模型**：ComfyUI 模式下自动复用内置模型，无需重复下载。

---

## ⚙️ 配置

复制 `.env.example` 为 `.env` 按需修改：

| 变量 | 说明 | 默认值 |
|---|---|---|
| `APP_PORT` | 服务端口 | `17860` |
| `APP_USERNAME` | 登录用户名（空=无认证） | `admin` |
| `APP_PASSWORD` | 登录密码 | 空 |
| `AUTO_UPDATE` | 是否自动 pip install | `0`（关闭） |
| `LLM_API_KEY` | AI 扩写 API Key | 空 |
| `LLM_API_BASE` | API 地址 | `https://api.deepseek.com/v1` |
| `LLM_MODEL` | 模型名称 | `deepseek-chat` |

**获取免费 API Key**：注册 [DeepSeek](https://platform.deepseek.com/) 即可。

---

## ⚠️ 注意事项

### 依赖安装

- **首次运行**时需要安装依赖（`pip install -r requirements.txt`），可能需要几分钟
- 如果遇到 `ModuleNotFoundError`，确保已执行 `pip install`
- ComfyUI 用户需要**在项目目录内**执行 pip install（依赖项目自身的 Python 环境）

### WD14 模型（图片反推）

- 模型文件 `model.onnx`（~1.2GB）需要放在 `models/eva02/` 目录
- **ComfyUI 用户**：自动复用 ComfyUI 内置 WD14 模型，无需额外下载
- **独立运行用户**：首次使用图片反推时自动从 HuggingFace 下载（需要网络）
- 国内用户可设置 `HF_ENDPOINT=https://hf-mirror.com` 加速下载

### 端口占用

- 默认端口 `17860`，如果被占用可在 `.env` 修改 `APP_PORT`
- ComfyUI 模式下使用 `17861` 端口，避免冲突

### 数据文件

- `danbooru.zh_CN.csv`：14万+ 标签翻译（必需）
- `characters.txt`：24万+ 角色数据（必需）
- `aliases.csv`：标签别名映射（可选）
- 以上文件缺失会导致相应功能不可用

### 标签分类文件

- `group_tags/zh_CN.yaml` 和 `default.yaml` 包含标签分类面板数据
- **不要用 Windows 记事本编辑**（会导致编码问题），推荐 VS Code
- 修改后可在 [yamllint.com](https://www.yamllint.com/) 验证格式

### 浏览器兼容

- 推荐使用 **Chrome / Edge / Firefox** 最新版
- 不支持 IE 浏览器

---

## 🐛 故障排除

| 问题 | 解决方法 |
|---|---|
| `ModuleNotFoundError: No module named 'xxx'` | `pip install -r requirements.txt` |
| 端口被占用 | 在 `.env` 中修改 `APP_PORT`，或 `netstat -ano \| findstr :17860` 查看占用进程 |
| 页面加载空白 | 检查浏览器控制台错误，清除缓存（Ctrl+F5） |
| 标签面板不显示 | 确认 `group_tags/zh_CN.yaml` 文件存在且格式正确 |
| 图片反推无反应 | 确认 `models/eva02/model.onnx` 存在（至少 200MB），或等待自动下载完成 |
| 随机标签按钮无反应 | 检查 `danbooru.zh_CN.csv` 是否存在于项目根目录 |
| ComfyUI 插件不加载 | 确认 `__init__.py` 在 custom_nodes 目录中，重启 ComfyUI |
| `gradio` 相关错误 | 独立运行不需要 gradio（已条件导入），如仍报错可 `pip install gradio` |

---

## 📁 项目结构

```
sd-webui-prompt-all-in-one-app/
├── app.py                  # FastAPI 主入口（独立运行）
├── __init__.py              # ComfyUI 节点注册入口
├── reverse_prompt.py        # WD14 图片反推模块
├── pyproject.toml           # pip 安装配置
├── requirements.txt         # Python 依赖列表
├── .env.example             # 环境变量模板
├── 启动.bat                 # Windows 启动脚本
│
├── static/                  # Web 前端
│   ├── index.html           # 主页面
│   ├── js/                  # JavaScript 模块
│   │   ├── ai-tools.js      # AI工具（随机抽取/扩写）
│   │   ├── anima-selectors.js  # 视觉选择器
│   │   ├── autocomplete.js  # 标签自动补全
│   │   ├── combo-manager.js # 组合管理
│   │   ├── reverse-prompt.js# 图片反推前端
│   │   └── unified-search.js# 统一搜索
│   ├── css/                 # 样式表
│   └── data/                # 前端数据缓存
│
├── web/                     # ComfyUI Web 扩展
│   └── prompt_all_in_one.js
│
├── models/eva02/            # WD14 模型目录
├── modules/                 # SD WebUI 兼容桩
├── danbooru.zh_CN.csv       # 14万+标签翻译
├── characters.txt           # 24万+角色数据
├── aliases.csv              # 别名映射
│
└── sd-webui-prompt-all-in-one/  # 原始扩展（Git 子模块）
    ├── group_tags/          # 标签分类 YAML
    ├── javascript/          # 扩展前端
    └── scripts/             # 扩展后端
```

---

## 🤝 致谢

- 原始项目：[Physton/sd-webui-prompt-all-in-one](https://github.com/Physton/sd-webui-prompt-all-in-one)
- 标签数据：[Danbooru](https://danbooru.donmai.us/)
- 翻译参考：[萌娘百科](https://zh.moegirl.org.cn/)、[52poke](https://wiki.52poke.com/)
- 视觉数据：[Comfyui-Anima-Tools](https://github.com/ThetaCursed/Comfyui-Anima-Tools)
- WD14 模型：[SmilingWolf/wd-eva02-large-tagger-v3](https://huggingface.co/SmilingWolf/wd-eva02-large-tagger-v3)

---

## 📄 License

MIT
