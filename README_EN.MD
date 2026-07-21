# sd-webui-prompt-all-in-one v2

[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-green)]()

A Stable Diffusion prompt editor and manager. **Standalone server** or **ComfyUI custom node**.

> Fork of [Physton/sd-webui-prompt-all-in-one](https://github.com/Physton/sd-webui-prompt-all-in-one) with major AI-assisted enhancements.

---

## ✨ Features

- 📝 Tag-based prompt editor with 140K+ Danbooru tags
- 🎲 Random tag extraction (12 NSFW + 11 Loli categories)
- 🎭 Character selector — 19 IPs, 740+ characters
- 🖼️ Visual selectors (artist/character/pose/bg/clothing)
- 🤖 AI prompt expansion (DeepSeek/OpenAI)
- 🔮 Reverse image tagging (WD14 model)
- 📦 Tag combo management
- 🎨 Anima/SDXL format import

---

## 🚀 Quick Start

### Standalone

```bash
git clone --recurse-submodules https://github.com/user/sd-webui-prompt-all-in-one.git
cd sd-webui-prompt-all-in-one/sd-webui-prompt-all-in-one-app
pip install -r requirements.txt
python app.py
# Open http://localhost:17860
```

### ComfyUI Custom Node

```bash
cd ComfyUI/custom_nodes
git clone --recurse-submodules https://github.com/user/sd-webui-prompt-all-in-one.git
cd sd-webui-prompt-all-in-one/sd-webui-prompt-all-in-one-app
pip install -r requirements.txt
```

After ComfyUI starts:
- Menu button: "🎨 提示词" → opens workbench
- Node: **PromptBuilder** (outputs positive/negative prompt strings)
- Double-click PromptBuilder node to open workbench

---

## 📄 License

MIT
