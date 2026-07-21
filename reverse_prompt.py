"""
图片提示词反推 (Image Prompt Reverse Engineering)
使用 EVA02 Large ONNX 模型从图片中提取 Danbooru 标签。

模型来源: SmilingWolf/wd-eva02-large-tagger-v3 (HuggingFace)
ONNX 模型文件需放在 models/eva02/ 目录下:
  - model.onnx           (~1.2GB, 视觉模型)
  - selected_tags.csv     (~300KB, 标签列表)

标签总量: 10861 (general 8106 + character 2751 + rating 4)
"""

import os
import csv
import numpy as np
from PIL import Image

MODEL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models', 'eva02')
MODEL_PATH = os.path.join(MODEL_DIR, 'model.onnx')
TAGS_PATH = os.path.join(MODEL_DIR, 'selected_tags.csv')

# 允许外部设置模型路径（ComfyUI 集成时使用）
_EXTERNAL_MODEL_PATH = None
_EXTERNAL_TAGS_PATH = None


def set_model_paths(model_path, tags_path):
    """外部设置 WD14 模型路径（ComfyUI 集成时由 __init__.py 调用）"""
    global _EXTERNAL_MODEL_PATH, _EXTERNAL_TAGS_PATH
    _EXTERNAL_MODEL_PATH = model_path
    _EXTERNAL_TAGS_PATH = tags_path


def _find_comfyui_wd14_model():
    """在 ComfyUI 目录树中搜索已有的 WD14 模型文件。
    返回 (model_path, tags_path) 或 (None, None)。
    搜索策略: 精准路径 → custom_nodes 递归 → models 递归 → 找不到自动下载。
    """
    # 从当前文件位置向上查找 ComfyUI 根目录
    current = os.path.dirname(os.path.abspath(__file__))
    comfy_root = None
    for _ in range(6):
        parent = os.path.dirname(current)
        if os.path.exists(os.path.join(parent, 'main.py')) and \
           os.path.exists(os.path.join(parent, 'nodes.py')):
            comfy_root = parent
            break
        current = parent

    if not comfy_root:
        return None, None

    def _find_model_in_dir(search_dir):
        """在指定目录及其子目录中递归查找 WD14 模型 (model.onnx >= 200MB + selected_tags.csv)"""
        if not os.path.isdir(search_dir):
            return None, None
        for root, dirs, files in os.walk(search_dir, followlinks=True):
            if 'model.onnx' in files and 'selected_tags.csv' in files:
                model = os.path.join(root, 'model.onnx')
                tags = os.path.join(root, 'selected_tags.csv')
                try:
                    if os.path.getsize(model) > 200 * 1024 * 1024:
                        print(f"[ReversePrompt] Found WD14 model: {root}")
                        return model, tags
                except OSError:
                    continue
        return None, None

    # 阶段1: 精准搜索（先检查最常见位置，速度快）
    precise_dirs = [
        os.path.join(comfy_root, 'models', 'wd14_tagger'),
        os.path.join(comfy_root, 'models', 'tagger'),
        os.path.join(comfy_root, 'models', 'WD14'),
        os.path.join(comfy_root, 'models', 'SmilingWolf'),
    ]
    for d in precise_dirs:
        model = os.path.join(d, 'model.onnx')
        tags = os.path.join(d, 'selected_tags.csv')
        try:
            if os.path.exists(model) and os.path.getsize(model) > 200 * 1024 * 1024 \
               and os.path.exists(tags):
                print(f"[ReversePrompt] Found WD14 model in ComfyUI: {d}")
                return model, tags
        except OSError:
            continue

    # 阶段2: custom_nodes 递归搜索（覆盖 comfyui-WD14-Tagger 等插件）
    custom_nodes_dir = os.path.join(comfy_root, 'custom_nodes')
    m, t = _find_model_in_dir(custom_nodes_dir)
    if m:
        return m, t

    # 阶段3: models 目录递归搜索（兜底）
    models_dir = os.path.join(comfy_root, 'models')
    m, t = _find_model_in_dir(models_dir)
    if m:
        return m, t

    return None, None


def _get_model_paths():
    """获取实际使用的模型路径（优先外部设置 > ComfyUI 搜索 > 默认）"""
    if _EXTERNAL_MODEL_PATH and os.path.exists(_EXTERNAL_MODEL_PATH):
        return _EXTERNAL_MODEL_PATH, _EXTERNAL_TAGS_PATH

    comfy_model, comfy_tags = _find_comfyui_wd14_model()
    if comfy_model:
        return comfy_model, comfy_tags

    return MODEL_PATH, TAGS_PATH

# HuggingFace 模型仓库 — SmilingWolf/wd-eva02-large-tagger-v3
HF_REPO = 'SmilingWolf/wd-eva02-large-tagger-v3'
HF_BASE = 'https://hf-mirror.com'
HF_MODEL_URL = f'{HF_BASE}/{HF_REPO}/resolve/main/model.onnx'
HF_TAGS_URL = f'{HF_BASE}/{HF_REPO}/resolve/main/selected_tags.csv'
HF_ALLOWED_HOSTS = ('hf-mirror.com', 'huggingface.co', 'cdn-lfs.huggingface.co', 'cdn-lfs-us-1.huggingface.co')

# ===== 标签中英翻译字典 =====
# 涵盖 WD14/EVA02 模型最常见的高频标签
TAG_ZH = {
    # ---- 基本属性 ----
    '1girl': '女孩', '1boy': '男孩', 'solo': '单人', 'multiple_girls': '多位女孩',
    '2girls': '两位女孩', '3girls': '三位女孩', '4girls': '四位女孩',
    '5girls': '五位女孩', '6+girls': '六位以上女孩', 'multiple_boys': '多位男孩',
    '2boys': '两位男孩', '1other': '其他', 'no_humans': '无人', 'male_focus': '男性焦点',
    'solo_focus': '单人焦点', 'animal_focus': '动物焦点', 'other_focus': '其他焦点',
    # ---- 人物特征 ----
    'long_hair': '长发', 'short_hair': '短发', 'medium_hair': '中长发',
    'very_long_hair': '超长发', 'absurdly_long_hair': '极长发', 'big_hair': '蓬松头发',
    'straight_hair': '直发', 'wavy_hair': '卷发', 'curly_hair': '卷曲发',
    'messy_hair': '凌乱发', 'floating_hair': '飘浮发', 'spiked_hair': '刺头发',
    'blonde_hair': '金发', 'brown_hair': '棕发', 'black_hair': '黑发',
    'white_hair': '白发', 'grey_hair': '灰发', 'blue_hair': '蓝发',
    'red_hair': '红发', 'pink_hair': '粉发', 'purple_hair': '紫发',
    'green_hair': '绿发', 'orange_hair': '橙发', 'aqua_hair': '水蓝发',
    'light_brown_hair': '浅棕发', 'silver_hair': '银发', 'multicolored_hair': '多色发',
    'two-tone_hair': '双色发', 'gradient_hair': '渐变发', 'streaked_hair': '挑染发',
    'colored_inner_hair': '内侧染发', 'split-color_hair': '分色发',
    'twintails': '双马尾', 'ponytail': '单马尾', 'side_ponytail': '侧马尾',
    'high_ponytail': '高马尾', 'low_twintails': '低双马尾', 'short_twintails': '短双马尾',
    'braid': '辫子', 'twin_braids': '双辫', 'side_braid': '侧辫', 'single_braid': '单辫',
    'french_braid': '法式辫', 'crown_braid': '皇冠辫', 'braided_ponytail': '编马尾',
    'bun': '丸子头', 'double_bun': '双丸子', 'single_hair_bun': '侧丸子',
    'cone_hair_bun': '锥形发髻', 'hime_cut': '姬发', 'bob_cut': '波波头',
    'ahoge': '呆毛', 'huge_ahoge': '大呆毛', 'antenna_hair': '天线发',
    'hair_between_eyes': '眼间发', 'hair_over_one_eye': '单眼遮发',
    'hair_over_eyes': '双眼遮发', 'eyes_visible_through_hair': '透发可见眼',
    'bangs': '刘海', 'blunt_bangs': '齐刘海', 'parted_bangs': '分刘海',
    'swept_bangs': '侧扫刘海', 'crossed_bangs': '交叉刘海', 'asymmetrical_bangs': '不对称刘海',
    'sidelocks': '鬓发', 'hair_intakes': '发进气口', 'hair_tubes': '发管',
    'hair_flaps': '发翼', 'hair_bun': '发髻', 'hair_bow': '发蝴蝶结',
    'hair_ribbon': '发丝带', 'hair_flower': '发花', 'hair_ornament': '发饰',
    'hairclip': '发夹', 'hairpin': '发簪', 'hairband': '发箍', 'hair_tie': '发绳',
    'hair_bell': '发铃', 'hair_rings': '发环', 'hair_scrunchie': '发圈',
    'hair_stick': '发簪', 'hair_bobbles': '发球', 'heart_hair_ornament': '心形发饰',
    'star_hair_ornament': '星形发饰', 'butterfly_hair_ornament': '蝶形发饰',
    'flower': '花', 'ribbon': '丝带', 'bow': '蝴蝶结', 'hair_ribbon': '发丝带',
    # ---- 眼睛 ----
    'blue_eyes': '蓝眼', 'red_eyes': '红眼', 'brown_eyes': '棕眼',
    'green_eyes': '绿眼', 'purple_eyes': '紫眼', 'yellow_eyes': '黄眼',
    'pink_eyes': '粉眼', 'aqua_eyes': '水蓝眼', 'grey_eyes': '灰眼',
    'black_eyes': '黑眼', 'orange_eyes': '橙眼', 'white_eyes': '白眼',
    'heterochromia': '异色瞳', 'multicolored_eyes': '多色瞳',
    'looking_at_viewer': '注视观众', 'looking_at_another': '注视他人',
    'looking_back': '回眸', 'looking_up': '仰视', 'looking_down': '俯视',
    'looking_to_the_side': '侧视', 'looking_afar': '远望', 'looking_ahead': '前视',
    'closed_eyes': '闭眼', 'half-closed_eyes': '半闭眼', 'one_eye_closed': '单眼闭',
    'empty_eyes': '无神眼', 'glowing_eyes': '发光眼', 'sparkling_eyes': '闪亮眼',
    'eyelashes': '睫毛', 'colored_eyelashes': '彩色睫毛',
    'eyebrows': '眉毛', 'thick_eyebrows': '粗眉', 'short_eyebrows': '短眉',
    'furrowed_brow': '皱眉', 'v-shaped_eyebrows': 'V形眉',
    'glasses': '眼镜', 'sunglasses': '墨镜', 'goggles': '护目镜',
    'eyepatch': '眼罩', 'eyeshadow': '眼影', 'eyeliner': '眼线',
    'mole_under_eye': '眼下痣', 'mole_under_mouth': '嘴下痣',
    'beauty_mark': '美人痣', 'freckles': '雀斑',
    # ---- 表情 ----
    'smile': '微笑', 'light_smile': '浅笑', 'grin': '咧嘴笑', 'laughing': '大笑',
    'smirk': '得意笑', 'smug': '傲慢', 'evil_smile': '邪笑', 'seductive_smile': '魅笑',
    'blush': '脸红', 'nose_blush': '鼻红', 'full-face_blush': '全脸红', 'light_blush': '微红',
    'embarrassed': '害羞', 'nervous': '紧张', 'shy': '羞涩',
    'crying': '哭泣', 'tears': '眼泪', 'tearing_up': '含泪', 'crying_with_eyes_open': '睁眼哭',
    'angry': '生气', 'annoyed': '恼怒', 'frown': '皱眉', 'pout': '噘嘴',
    'sad': '悲伤', 'upset': '沮丧', 'scared': '害怕', 'surprised': '惊讶',
    'shocked': '震惊', 'expressionless': '无表情', 'serious': '严肃',
    'happy': '开心', 'sleepy': '困倦', 'bored': '无聊',
    'open_mouth': '张嘴', 'closed_mouth': '闭嘴', 'parted_lips': '微张唇',
    'tongue': '舌头', 'tongue_out': '吐舌', 'licking_lips': '舔唇',
    'teeth': '牙齿', 'sharp_teeth': '尖牙', 'clenched_teeth': '咬紧牙',
    'fang': '虎牙', 'fangs': '尖牙', 'skin_fang': '肤虎牙',
    'saliva': '唾液', 'drooling': '流口水', 'sweat': '汗水', 'sweatdrop': '汗滴',
    'flying_sweatdrops': '飞汗滴', 'nosebleed': '流鼻血',
    'vein': '青筋', 'anger_vein': '怒筋',
    'ahegao': '阿嘿颜', 'naughty_face': '色脸', 'torogao': '陶醉脸',
    'wince': '畏缩', 'wavy_mouth': '波浪嘴', 'chestnut_mouth': '栗子嘴',
    'triangle_mouth': '三角嘴', 'dot_nose': '点鼻',
    'heart-shaped_pupils': '心形瞳', 'star-shaped_pupils': '星形瞳',
    'symbol-shaped_pupils': '符号瞳', 'slit_pupils': '竖瞳',
    # ---- 身体特征 ----
    'breasts': '胸部', 'large_breasts': '巨乳', 'huge_breasts': '超巨乳',
    'medium_breasts': '中胸', 'small_breasts': '小胸', 'flat_chest': '平胸',
    'hanging_breasts': '垂胸', 'bouncing_breasts': '弹胸', 'breasts_apart': '胸分开',
    'between_breasts': '胸间', 'breasts_squeezed_together': '挤胸',
    'nipples': '乳头', 'puffy_nipples': '蓬松乳头', 'inverted_nipples': '内陷乳头',
    'areola': '乳晕', 'large_areolae': '大乳晕', 'areola_slip': '乳晕露出',
    'underboob': '下乳', 'sideboob': '侧乳', 'cleavage': '乳沟',
    'navel': '肚脐', 'stomach': '腹部', 'midriff': '露腰', 'belly': '肚子',
    'thighs': '大腿', 'thick_thighs': '粗腿', 'thigh_gap': '腿缝',
    'legs': '腿', 'long_legs': '长腿', 'wide_hips': '宽臀',
    'arms': '手臂', 'hands': '手', 'fingers': '手指', 'fingernails': '指甲',
    'long_fingernails': '长指甲', 'sharp_fingernails': '尖指甲', 'nail_polish': '指甲油',
    'feet': '脚', 'toes': '脚趾', 'soles': '脚底', 'barefoot': '赤脚',
    'collarbone': '锁骨', 'shoulder_blades': '肩胛骨', 'ribs': '肋骨',
    'back': '后背', 'bare_back': '露背', 'bare_shoulders': '露肩',
    'bare_arms': '露臂', 'bare_legs': '露腿', 'armpits': '腋下',
    'ass': '臀部', 'butt': '臀部', 'huge_ass': '巨臀',
    'nude': '裸体', 'completely_nude': '全裸', 'topless': '裸上',
    'bottomless': '裸下', 'no_bra': '未穿胸罩', 'no_panties': '未穿内裤',
    'tan': '晒黑', 'tanlines': '晒痕', 'dark_skin': '深肤色',
    'pale_skin': '白肤', 'white_skin': '白肤', 'blue_skin': '蓝肤',
    'red_skin': '红肤', 'green_skin': '绿肤', 'grey_skin': '灰肤',
    'purple_skin': '紫肤', 'colored_skin': '彩色肤', 'multicolored_skin': '多色肤',
    'muscular': '肌肉', 'toned': '结实', 'curvy': '曲线', 'plump': '丰满',
    'fat': '肥胖', 'chibi': 'Q版', 'loli': '萝莉', 'shota': '正太',
    'old': '老人', 'old_man': '老年男', 'old_woman': '老年女',
    'tattoo': '纹身', 'scar': '疤痕', 'scar_on_face': '面疤',
    'scar_across_eye': '眼过疤', 'scar_on_cheek': '颊疤',
    'mole': '痣', 'freckles': '雀斑', 'beard': '胡须', 'mustache': '八字胡',
    'facial_hair': '面毛', 'stubble': '胡茬', 'goatee': '山羊胡',
    'pointy_ears': '尖耳', 'elf': '精灵', 'horns': '角', 'demon_horns': '恶魔角',
    'tail': '尾巴', 'wings': '翅膀', 'halo': '光环', 'mechanical_halo': '机械光环',
    'animal_ears': '兽耳', 'cat_ears': '猫耳', 'dog_ears': '犬耳',
    'fox_ears': '狐耳', 'rabbit_ears': '兔耳', 'raccoon_ears': '浣熊耳',
    'bear_ears': '熊耳', 'cow_ears': '牛耳', 'horse_ears': '马耳',
    'mouse_ears': '鼠耳', 'lion_ears': '狮耳', 'tiger_ears': '虎耳',
    'wolf_ears': '狼耳', 'extra_ears': '额外耳',
    'cat_tail': '猫尾', 'fox_tail': '狐尾', 'dog_tail': '犬尾',
    'rabbit_tail': '兔尾', 'raccoon_tail': '浣熊尾', 'horse_tail': '马尾',
    'wolf_tail': '狼尾', 'tiger_tail': '虎尾', 'dragon_tail': '龙尾',
    'demon_tail': '恶魔尾', 'fish_tail': '鱼尾', 'bird_wings': '鸟翼',
    'angel_wings': '天使翼', 'demon_wings': '恶魔翼', 'bat_wings': '蝠翼',
    'feathered_wings': '羽翼', 'fairy_wings': '仙翼', 'butterfly_wings': '蝶翼',
    'mechanical_wings': '机械翼', 'dragon_wings': '龙翼',
    'cat_girl': '猫娘', 'fox_girl': '狐娘', 'dog_girl': '犬娘',
    'rabbit_girl': '兔娘', 'wolf_girl': '狼娘', 'dragon_girl': '龙娘',
    'cow_girl': '牛娘', 'horse_girl': '马娘', 'demon_girl': '恶魔娘',
    'monster_girl': '怪物娘', 'magical_girl': '魔法少女', 'furry': '兽人',
    'robot': '机器人', 'android': '安卓', 'cyborg': '改造人',
    'doll': '人偶', 'giant': '巨人', 'fairy': '仙子', 'mermaid': '人鱼',
    'vampire': '吸血鬼', 'zombie': '僵尸', 'ghost': '幽灵',
    'angel': '天使', 'demon': '恶魔', 'oni': '鬼', 'monster': '怪物',
    'kemonomimi_mode': '兽耳模式', 'nekomata': '猫又',
    # ---- 服装 ----
    'dress': '连衣裙', 'shirt': '衬衫', 'skirt': '裙子', 'pants': '裤子',
    'shorts': '短裤', 'jeans': '牛仔裤', 'jacket': '外套', 'coat': '大衣',
    'sweater': '毛衣', 'hoodie': '连帽卫衣', 'vest': '背心/马甲',
    'suit': '西装', 'uniform': '制服', 'school_uniform': '校服',
    'serafuku': '水手服', 'sailor': '水手服', 'blazer': '西装外套',
    'cardigan': '开衫', 'tank_top': '吊带', 'crop_top': '露脐上衣',
    'bodysuit': '紧身衣', 'leotard': '体操服', 'gym_uniform': '运动服',
    'swimsuit': '泳装', 'bikini': '比基尼', 'one-piece_swimsuit': '连体泳装',
    'school_swimsuit': '校园泳装', 'competition_swimsuit': '竞技泳装',
    'bikini_armor': '比基尼盔甲', 'sling_shot_swimsuit': '弹弓泳装',
    'underwear': '内衣', 'bra': '胸罩', 'panties': '内裤', 'thong': '丁字裤',
    'lingerie': '性感内衣', 'camisole': '吊带背心', 'babydoll': '娃娃装',
    'kimono': '和服', 'yukata': '浴衣', 'hakama': '袴', 'obi': '腰带',
    'chinese_clothes': '中式服装', 'china_dress': '旗袍', 'cheongsam': '旗袍',
    'japanese_clothes': '日式服装', 'miko': '巫女', 'ninja': '忍者',
    'maid': '女仆', 'maid_headdress': '女仆头饰', 'maid_apron': '女仆围裙',
    'nurse': '护士', 'police': '警察', 'military': '军装',
    'military_uniform': '军服', 'armor': '盔甲', 'helmet': '头盔',
    'crown': '皇冠', 'tiara': '头冠', 'circlet': '头环', 'mini_crown': '小皇冠',
    'apron': '围裙', 'waitress': '女服务员', 'cheerleader': '啦啦队',
    'santa': '圣诞老人', 'halloween': '万圣节', 'cosplay': '角色扮演',
    'hood': '兜帽', 'cape': '披风', 'cloak': '斗篷', 'robe': '长袍',
    'scarf': '围巾', 'necktie': '领带', 'bowtie': '领结', 'ascot': '领巾',
    'belt': '腰带', 'suspenders': '吊带', 'gloves': '手套',
    'elbow_gloves': '长手套', 'fingerless_gloves': '露指手套',
    'socks': '袜子', 'thighhighs': '过膝袜', 'kneehighs': '中筒袜',
    'pantyhose': '连裤袜', 'stockings': '长袜', 'fishnets': '网袜',
    'loose_socks': '泡泡袜', 'tabi': '足袋', 'sandals': '凉鞋',
    'shoes': '鞋子', 'boots': '靴子', 'high_heels': '高跟鞋',
    'loafers': '乐福鞋', 'sneakers': '运动鞋', 'mary_janes': '玛丽珍鞋',
    'geta': '木屐', 'zouri': '草履', 'slippers': '拖鞋',
    'hat': '帽子', 'beret': '贝雷帽', 'baseball_cap': '棒球帽',
    'sun_hat': '遮阳帽', 'straw_hat': '草帽', 'top_hat': '高帽',
    'santa_hat': '圣诞帽', 'witch_hat': '巫师帽', 'mini_top_hat': '小高帽',
    'bonnet': '软帽', 'hood': '兜帽', 'visor_cap': '遮阳帽',
    'headphones': '耳机', 'headset': '头戴耳机', 'earphones': '耳塞',
    'jewelry': '首饰', 'necklace': '项链', 'choker': '项圈',
    'earrings': '耳环', 'bracelet': '手链', 'ring': '戒指',
    'watch': '手表', 'wristwatch': '腕表', 'anklet': '脚链',
    'piercing': '穿孔', 'navel_piercing': '脐环', 'ear_piercing': '耳洞',
    'bag': '包', 'backpack': '背包', 'handbag': '手提包',
    'school_bag': '书包', 'pouch': '小包', 'randoseru': '日本书包',
    'weapon': '武器', 'sword': '剑', 'katana': '日本刀', 'gun': '枪',
    'rifle': '步枪', 'sniper_rifle': '狙击枪', 'submachine_gun': '冲锋枪',
    'spear': '矛', 'polearm': '长柄武器', 'axe': '斧', 'hammer': '锤',
    'dagger': '匕首', 'knife': '刀', 'bow_(weapon)': '弓', 'arrow': '箭',
    'shield': '盾', 'staff': '法杖', 'wand': '魔杖', 'scythe': '镰刀',
    'whip': '鞭子', 'chainsaw': '电锯', 'scissors': '剪刀',
    'umbrella': '伞', 'parasol': '阳伞', 'oil-paper_umbrella': '油纸伞',
    'broom': '扫帚', 'book': '书', 'phone': '电话', 'cellphone': '手机',
    'smartphone': '智能手机', 'camera': '相机', 'microphone': '麦克风',
    'musical_instrument': '乐器', 'guitar': '吉他', 'piano': '钢琴',
    'violin': '小提琴', 'flute': '笛子', 'trumpet': '小号',
    'food': '食物', 'drink': '饮料', 'tea': '茶', 'coffee': '咖啡',
    'cake': '蛋糕', 'candy': '糖果', 'ice_cream': '冰淇淋',
    'lollipop': '棒棒糖', 'popsicle': '冰棍', 'bottle': '瓶子',
    'cup': '杯子', 'mug': '马克杯', 'wine_glass': '酒杯', 'teacup': '茶杯',
    'plate': '盘子', 'bowl': '碗', 'fork': '叉子', 'spoon': '勺子',
    'chopsticks': '筷子', 'knife': '刀', 'tray': '托盘',
    'stuffed_animal': '毛绒玩偶', 'stuffed_toy': '填充玩偶',
    'teddy_bear': '泰迪熊', 'pillow': '枕头', 'dakimakura': '抱枕',
    'balloon': '气球', 'flower': '花', 'rose': '玫瑰',
    'cherry_blossoms': '樱花', 'sunflower': '向日葵', 'lily_(flower)': '百合花',
    'hibiscus': '木槿', 'petals': '花瓣', 'falling_petals': '落花',
    'leaf': '叶子', 'autumn_leaves': '秋叶', 'maple_leaf': '枫叶',
    'plant': '植物', 'tree': '树', 'bamboo': '竹子', 'vine': '藤蔓',
    'grass': '草', 'mushroom': '蘑菇', 'fruit': '水果', 'apple': '苹果',
    'strawberry': '草莓', 'cherry': '樱桃', 'peach': '桃子', 'watermelon': '西瓜',
    'heart': '爱心', 'star': '星星', 'moon': '月亮', 'crescent_moon': '新月',
    'full_moon': '满月', 'sun': '太阳', 'cloud': '云', 'rain': '雨',
    'snow': '雪', 'snowflakes': '雪花', 'lightning': '闪电', 'fire': '火',
    'water': '水', 'ocean': '海洋', 'sea': '海', 'lake': '湖', 'river': '河',
    'beach': '海滩', 'sand': '沙', 'ice': '冰', 'smoke': '烟',
    'bubble': '气泡', 'sparkle': '闪光', 'glowing': '发光',
    # ---- 姿势/构图 ----
    'standing': '站立', 'sitting': '坐着', 'lying': '躺着',
    'kneeling': '跪着', 'squatting': '蹲着', 'crouching': '俯身',
    'walking': '行走', 'running': '跑步', 'jumping': '跳跃',
    'floating': '漂浮', 'flying': '飞行', 'falling': '坠落',
    'sleeping': '睡觉', 'resting': '休息', 'bending': '弯腰',
    'stretching': '伸展', 'dancing': '跳舞', 'fighting': '战斗',
    'reaching': '伸手', 'pointing': '指向', 'pointing_at_viewer': '指向观众',
    'waving': '挥手', 'holding': '拿着', 'grabbing': '抓取',
    'carrying': '搬运', 'lifting': '举起', 'pulling': '拉',
    'pushing': '推', 'throwing': '投掷', 'catching': '接住',
    'hands_up': '抬手', 'arms_up': '举臂', 'arms_behind_back': '手臂背后',
    'arms_behind_head': '手臂头后', 'arms_at_sides': '手臂两侧',
    'crossed_arms': '双臂交叉', 'hands_on_hips': '手叉腰',
    'hand_on_own_hip': '单手叉腰', 'hand_on_own_chest': '手放胸口',
    'hand_on_own_face': '手摸脸', 'hand_on_own_head': '手摸头',
    'hand_up': '单手举', 'one_hand_up': '单手举起',
    'own_hands_together': '双手合十', 'own_hands_clasped': '双手紧握',
    'finger_to_mouth': '手指抵嘴', 'hand_to_own_mouth': '手捂嘴',
    'legs_up': '抬腿', 'leg_up': '单腿抬', 'legs_apart': '腿分开',
    'legs_together': '腿并拢', 'crossed_legs': '腿交叉',
    'spread_legs': '腿张开', 'knee_up': '抬膝', 'knees_up': '双膝抬',
    'on_back': '仰卧', 'on_stomach': '俯卧', 'on_side': '侧卧',
    'on_bed': '在床上', 'on_chair': '在椅上', 'on_floor': '在地上',
    'on_ground': '在地面', 'on_one_knee': '单膝跪',
    'all_fours': '四肢着地', 'spread_arms': '张开双臂',
    'straddling': '跨坐', 'upside-down': '倒立',
    'from_behind': '背影', 'from_above': '俯视', 'from_below': '仰视',
    'from_side': '侧视角', 'profile': '侧脸', 'facing_viewer': '面向观众',
    'facing_away': '背向观众', 'facing_another': '面向他人',
    'close-up': '特写', 'full_body': '全身', 'upper_body': '上半身',
    'lower_body': '下半身', 'portrait': '半身像', 'dutch_angle': '斜角',
    'cowboy_shot': '牛仔镜', 'wide_shot': '广角', 'head_out_of_frame': '头部出框',
    'feet_out_of_frame': '脚部出框', 'out_of_frame': '出框',
    # ---- 背景/场景 ----
    'simple_background': '简单背景', 'white_background': '白色背景',
    'black_background': '黑色背景', 'grey_background': '灰色背景',
    'blue_background': '蓝色背景', 'pink_background': '粉色背景',
    'red_background': '红色背景', 'yellow_background': '黄色背景',
    'green_background': '绿色背景', 'brown_background': '棕色背景',
    'purple_background': '紫色背景', 'orange_background': '橙色背景',
    'dark_background': '暗色背景', 'gradient_background': '渐变背景',
    'transparent_background': '透明背景', 'blurry_background': '模糊背景',
    'starry_background': '星空背景', 'floral_background': '花纹背景',
    'checkered_background': '格子背景', 'striped_background': '条纹背景',
    'two-tone_background': '双色背景', 'multicolored_background': '多色背景',
    'outdoors': '户外', 'indoors': '室内', 'scenery': '风景',
    'sky': '天空', 'blue_sky': '蓝天', 'cloudy_sky': '多云天空',
    'night_sky': '夜空', 'starry_sky': '星空', 'sunset': '日落',
    'sunrise': '日出', 'day': '白天', 'night': '夜晚',
    'cityscape': '都市风景', 'city': '城市', 'landscape': '风景',
    'nature': '自然', 'mountain': '山', 'hill': '丘陵', 'field': '田野',
    'forest': '森林', 'desert': '沙漠', 'beach': '海滩', 'ocean': '海洋',
    'ruins': '废墟', 'space': '太空', 'underwater': '水下',
    'building': '建筑', 'house': '房子', 'room': '房间',
    'classroom': '教室', 'bedroom': '卧室', 'bathroom': '浴室',
    'kitchen': '厨房', 'living_room': '客厅', 'school': '学校',
    'library': '图书馆', 'office': '办公室', 'hospital': '医院',
    'church': '教堂', 'temple': '寺庙', 'shrine': '神社',
    'rooftop': '屋顶', 'balcony': '阳台', 'window': '窗户', 'door': '门',
    'wall': '墙', 'floor': '地板', 'ceiling': '天花板',
    'brick_wall': '砖墙', 'wooden_floor': '木地板', 'tile_floor': '瓷砖地',
    'checkered_floor': '格子地板', 'stairs': '楼梯',
    'bed': '床', 'chair': '椅子', 'table': '桌子', 'desk': '书桌',
    'couch': '沙发', 'bench': '长椅', 'mirror': '镜子',
    'bookshelf': '书架', 'shelf': '架子', 'curtains': '窗帘',
    'window': '窗户', 'lamp': '灯', 'lantern': '灯笼',
    'candle': '蜡烛', 'computer': '电脑', 'television': '电视',
    'monitor': '显示器', 'keyboard': '键盘', 'game_controller': '游戏手柄',
    'pool': '游泳池', 'onsen': '温泉', 'bath': '浴室', 'bathtub': '浴缸',
    'shower': '淋浴', 'toilet': '厕所', 'road': '道路', 'street': '街道',
    'path': '小路', 'bridge': '桥', 'fence': '围栏', 'gate': '大门',
    'garden': '花园', 'park': '公园', 'playground': '操场',
    'torii': '鸟居', 'shrine': '神社', 'temple': '寺庙',
    'castle': '城堡', 'tower': '塔', 'wall': '城墙',
    # ---- 画面特效 ----
    'monochrome': '单色', 'greyscale': '灰度', 'sepia': '老照片',
    'sketch': '素描', 'lineart': '线稿', 'watercolor_(medium)': '水彩',
    'traditional_media': '传统画材', 'graphite_(medium)': '铅笔',
    'marker_(medium)': '马克笔', 'painting_(medium)': '油画',
    'limited_palette': '有限调色', 'spot_color': '点彩',
    'blurry': '模糊', 'blurry_foreground': '前景模糊', 'blurry_background': '背景模糊',
    'depth_of_field': '景深', 'motion_blur': '动态模糊', 'lens_flare': '镜头光晕',
    'chromatic_aberration': '色差', 'film_grain': '胶片颗粒',
    'bokeh': '散景', 'backlighting': '背光', 'sunlight': '阳光',
    'light_particles': '光粒子', 'light_rays': '光束',
    'dark': '暗色调', 'shadow': '阴影', 'silhouette': '剪影',
    'glowing': '发光', 'sparkle': '闪光', 'aura': '气场',
    'speed_lines': '速度线', 'motion_lines': '动态线',
    'emphasis_lines': '强调线', 'action_lines': '动作线',
    'border': '边框', 'white_border': '白边框', 'black_border': '黑边框',
    'outside_border': '外边框', 'letterboxed': '宽屏框',
    'speech_bubble': '对话泡', 'thought_bubble': '思考泡',
    'scream_bubble': '尖叫泡', 'sound_effects': '音效', 'onomatopoeia': '拟声词',
    'text_focus': '文字焦点', 'english_text': '英文文字',
    'chinese_text': '中文文字', 'japanese_text': '日文文字',
    'korean_text': '韩文文字', 'logo': '标志', 'watermark': '水印',
    'signature': '签名', 'artist_name': '画师名', 'copyright_name': '版权名',
    'character_name': '角色名', 'web_address': '网址',
    'twitter_username': 'Twitter名', 'patreon_username': 'Patreon名',
    'cover_page': '封面', 'doujin_cover': '同人封面', 'magazine_cover': '杂志封面',
    '4koma': '四格漫画', 'comic': '漫画', 'manga': '漫画',
    'doujinshi': '同人志', 'sketch': '素描', 'lineart': '线稿',
    'rough': '草稿', 'doodle': '涂鸦', 'reference_sheet': '参考图',
    'multiple_views': '多视角', 'character_sheet': '角色设定',
    'official_art': '官方图', 'fan_art': '同人图', 'parody': '戏仿',
    'cosplay': '角色扮演', 'photo': '照片', 'realistic': '写实',
    '3d': '3D', '2d': '2D', 'pixel_art': '像素画',
    'photo_background': '照片背景', 'animated': '动图',
    # ---- 分级 ----
    'general': '全年龄', 'sensitive': '敏感', 'questionable': '擦边',
    'explicit': '色情', 'nsfw': 'NSFW', 'safe': '安全',
    'rating:safe': '全年龄', 'rating:questionable': '擦边',
    'rating:explicit': '显式', 'suggestive': '暗示',
    # ---- 人物关系 ----
    'solo': '单人', 'couple': '情侣', 'twins': '双胞胎',
    'sisters': '姐妹', 'brothers': '兄弟', 'siblings': '兄弟姐妹',
    'mother': '母亲', 'father': '父亲', 'daughter': '女儿',
    'son': '儿子', 'family': '家庭', 'everyone': '全体',
    'yuri': '百合', 'yaoi': '耽美', 'hetero': '异性',
    'hug': '拥抱', 'kiss': '接吻', 'holding_hands': '牵手',
    'hand_on_another\'s_head': '摸头', 'hand_on_another\'s_shoulder': '搭肩',
}

def translate_tag(tag_name: str) -> str:
    """查询标签的中文翻译，找不到则返回空字符串。"""
    return TAG_ZH.get(tag_name, '')

# 模型预处理参数 (CLIP ViT 标准归一化)
IMAGE_SIZE = 448
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)

# 全局缓存
_ort_session = None
_tag_names = None      # list of (tag_id, name, category)
_tag_counts = None     # list of count (Danbooru 出现次数)
_rating_indexes = None  # indexes of rating tags
_character_indexes = None
_general_indexes = None


def _ensure_model():
    """确保模型文件存在且完整，不存在或损坏则下载。
    下载优先级: ComfyUI models/wd14_tagger/ > 插件内置 models/eva02/
    这样模型可以被其他插件复用，且不会因重装插件而丢失。
    """
    model_path, tags_path = _get_model_paths()

    # 如果默认路径指向插件内部（没有在 ComfyUI 中找到模型），
    # 尝试将下载目标改为 ComfyUI 的 models/wd14_tagger/ 目录
    if model_path == MODEL_PATH:
        comfy_root = None
        current = os.path.dirname(os.path.abspath(__file__))
        for _ in range(6):
            parent = os.path.dirname(current)
            if os.path.exists(os.path.join(parent, 'main.py')) and \
               os.path.exists(os.path.join(parent, 'nodes.py')):
                comfy_root = parent
                break
            current = parent
        if comfy_root:
            shared_dir = os.path.join(comfy_root, 'models', 'wd14_tagger')
            shared_model = os.path.join(shared_dir, 'model.onnx')
            shared_tags = os.path.join(shared_dir, 'selected_tags.csv')
            # 如果 ComfyUI 共享目录已有完整模型，优先使用
            if os.path.exists(shared_model) and os.path.getsize(shared_model) > 200 * 1024 * 1024 \
               and os.path.exists(shared_tags):
                model_path, tags_path = shared_model, shared_tags
            else:
                # ComfyUI 共享目录没有模型，检查插件内部是否已有完整模型
                if os.path.exists(model_path) and os.path.getsize(model_path) > 200 * 1024 * 1024:
                    # 插件内部已有，移动到共享目录（避免重复下载）
                    print(f"[ReversePrompt] Moving existing model from plugin to {shared_dir}")
                    os.makedirs(shared_dir, exist_ok=True)
                    import shutil
                    shutil.move(model_path, shared_model)
                    if os.path.exists(tags_path):
                        shutil.move(tags_path, shared_tags)
                    model_path, tags_path = shared_model, shared_tags
                else:
                    # 都没有，下载到 ComfyUI 共享目录
                    model_path, tags_path = shared_model, shared_tags

    model_dir = os.path.dirname(model_path) if model_path else MODEL_DIR
    os.makedirs(model_dir, exist_ok=True)

    # model.onnx 应至少 200MB 才算完整
    min_model_size = 200 * 1024 * 1024
    if os.path.exists(model_path) and os.path.getsize(model_path) < min_model_size:
        print(f"[ReversePrompt] model.onnx is incomplete ({os.path.getsize(model_path)} bytes), re-downloading...")
        os.remove(model_path)

    if not os.path.exists(model_path):
        _download_file(HF_MODEL_URL, model_path)

    if not os.path.exists(tags_path):
        _download_file(HF_TAGS_URL, tags_path)


def _download_file(url, dest, max_retries=3):
    """带进度条和断点续传的下载（仅允许 HuggingFace 域名）。"""
    import requests
    import time
    from urllib.parse import urlparse

    # 安全校验：仅允许 HTTPS + 白名单域名
    parsed = urlparse(url)
    if parsed.scheme != 'https':
        raise ValueError(f'Rejected insecure URL scheme: {parsed.scheme}')
    hostname = parsed.hostname or ''
    if not any(hostname == allowed or hostname.endswith('.' + allowed) for allowed in HF_ALLOWED_HOSTS):
        raise ValueError(f'Rejected untrusted host: {hostname}')
    print(f"[ReversePrompt] Downloading {os.path.basename(dest)} from {url} ...")

    for attempt in range(max_retries):
        try:
            # 检查已有文件大小（断点续传）
            resume_pos = 0
            if os.path.exists(dest):
                resume_pos = os.path.getsize(dest)
                if resume_pos > 0:
                    print(f"[ReversePrompt]   Resuming from {resume_pos // (1024*1024)} MB ...")

            headers = {}
            if resume_pos > 0:
                headers['Range'] = f'bytes={resume_pos}-'

            resp = requests.get(url, stream=True, timeout=(30, 300), headers=headers)
            if resume_pos > 0 and resp.status_code == 206:
                pass  # Partial Content, expected
            elif resume_pos > 0 and resp.status_code == 200:
                # Server doesn't support Range, restart
                print("[ReversePrompt]   Server does not support resume, restarting...")
                resume_pos = 0
            resp.raise_for_status()

            total = resume_pos + int(resp.headers.get('content-length', 0))
            if resume_pos == 0:
                total = int(resp.headers.get('content-length', 0))

            mode = 'ab' if resume_pos > 0 else 'wb'
            downloaded = resume_pos
            with open(dest, mode) as f:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total > 0:
                            pct = downloaded / total * 100
                            print(f"\r[ReversePrompt]   {downloaded // (1024*1024)}/{total // (1024*1024)} MB ({pct:.0f}%)", end='', flush=True)
            print(f"\n[ReversePrompt] Downloaded {os.path.basename(dest)} ({downloaded // (1024*1024)} MB)")
            return  # Success
        except Exception as e:
            print(f"\n[ReversePrompt] Download attempt {attempt+1}/{max_retries} failed: {e}")
            if attempt < max_retries - 1:
                wait = (attempt + 1) * 5
                print(f"[ReversePrompt]   Retrying in {wait}s ...")
                time.sleep(wait)
            else:
                raise


def _load_model():
    """加载 ONNX 模型和标签列表（全局缓存）。"""
    global _ort_session, _tag_names, _tag_counts, _rating_indexes, _character_indexes, _general_indexes

    _ensure_model()

    import onnxruntime

    # 加载 ONNX 模型
    if _ort_session is None:
        model_path, tags_path = _get_model_paths()
        print(f"[ReversePrompt] Loading ONNX model from {model_path} ...")
        _ort_session = onnxruntime.InferenceSession(
            model_path,
            providers=['CPUExecutionProvider']
        )
        print(f"[ReversePrompt] Model loaded. Input: {_ort_session.get_inputs()[0].name}, "
              f"Output: {_ort_session.get_outputs()[0].name}")

    # 加载标签列表
    if _tag_names is None:
        _tag_names = []
        _tag_counts = []
        _rating_indexes = []
        _character_indexes = []
        _general_indexes = []
        model_path, tags_path = _get_model_paths()
        with open(tags_path, encoding='utf-8') as f:
            reader = csv.reader(f)
            header = next(reader, None)  # skip header: tag_id,name,category,count
            for i, row in enumerate(reader):
                if len(row) >= 3:
                    tag_id = row[0].strip()
                    name = row[1].strip()
                    category = row[2].strip()
                    count = int(row[3].strip()) if len(row) >= 4 else 0
                    _tag_names.append((tag_id, name, category))
                    _tag_counts.append(count)
                    if category == '9':
                        _rating_indexes.append(i)
                    elif category == '4':
                        _character_indexes.append(i)
                    else:
                        _general_indexes.append(i)
        print(f"[ReversePrompt] Loaded {len(_tag_names)} tags "
              f"(general: {len(_general_indexes)}, "
              f"character: {len(_character_indexes)}, "
              f"rating: {len(_rating_indexes)})")


def preprocess_image(image: Image.Image, target_size: int = None) -> np.ndarray:
    """
    预处理图片为 WD14 模型输入格式（参照 ComfyUI-WD14-Tagger 官方实现）。

    - 等比例缩放至目标尺寸内，白色填充为正方形
    - RGB → BGR 转换
    - 不做归一化，直接使用 0-255 原始像素值
    - 返回 shape (1, H, W, 3) float32 numpy array

    Args:
        image: PIL Image 对象
        target_size: 目标尺寸，默认 IMAGE_SIZE (448)
    """
    if target_size is None:
        target_size = IMAGE_SIZE

    # 确保 RGB
    if image.mode != 'RGB':
        image = image.convert('RGB')

    # 等比例缩放：最长边缩放到 target_size
    ratio = float(target_size) / max(image.size)
    new_size = tuple(int(x * ratio) for x in image.size)
    image = image.resize(new_size, Image.LANCZOS)

    # 白色填充为正方形
    square = Image.new("RGB", (target_size, target_size), (255, 255, 255))
    square.paste(image, ((target_size - new_size[0]) // 2,
                         (target_size - new_size[1]) // 2))

    # 转 numpy array: HWC, 0-255
    arr = np.array(square).astype(np.float32)

    # RGB → BGR（WD14 模型使用 BGR 输入）
    arr = arr[:, :, ::-1]

    # 添加 batch 维度: (1, H, W, 3)
    arr = np.expand_dims(arr, axis=0)
    return arr


# ===== 标签语义分类关键词 =====
# 基于标签名中的关键词将 general 标签细分为：背景/服装/姿势/表情
_SUBCATEGORY_RULES = {
    'background': [
        'background', 'scenery', 'sky', 'skyline', 'building', 'room', 'indoor',
        'outdoor', 'outdoors', 'landscape', 'cityscape', 'wall', 'floor', 'ground',
        'water', 'ocean', 'sea', 'river', 'lake', 'tree', 'forest', 'grass',
        'flower', 'field', 'mountain', 'cloud', 'beach', 'night', 'day',
        'sunset', 'sunrise', 'window', 'door', 'ceiling', 'nature', 'street',
        'road', 'path', 'garden', 'park', 'school', 'classroom', 'bedroom',
        'bathroom', 'kitchen', 'rooftop', 'alley', 'bridge', 'fence', 'railway',
        'station', 'ruins', 'underwater', 'space', 'horizon', 'hill', 'desert',
        'snow', 'rain', 'lighting', 'city', 'stairs', 'tatami', 'pool',
        'onsen', 'bath', 'house', 'bookshelf', 'shelf', 'desk', 'chair', 'table',
        'bed', 'couch', 'bench', 'mirror', 'curtains', 'window', 'tiles',
        'wooden_floor', 'brick_wall', 'checkered_floor', 'tile_floor',
        'night_sky', 'cloudy_sky', 'blue_sky', 'starry_sky', 'starry_background',
        'gradient_background', 'white_background', 'black_background',
        'grey_background', 'blue_background', 'pink_background', 'red_background',
        'yellow_background', 'green_background', 'brown_background',
        'orange_background', 'purple_background', 'dark_background',
        'simple_background', 'transparent_background', 'blurry_background',
        'floral_background', 'striped_background', 'checkered_background',
        'polka_dot_background', 'multicolored_background', 'two-tone_background',
    ],
    'clothing': [
        'dress', 'shirt', 'skirt', 'pants', 'shoes', 'boots', 'hat', 'jacket',
        'coat', 'uniform', 'swimsuit', 'bikini', 'underwear', 'gloves', 'socks',
        'stockings', 'ribbon', 'bow', 'bowtie', 'belt', 'tie', 'scarf', 'cape',
        'armor', 'glasses', 'crown', 'earrings', 'necklace', 'bracelet', 'watch',
        'bag', 'hoodie', 'sweater', 'jeans', 'shorts', 'suit', 'kimono',
        'hakama', 'apron', 'collar', 'sleeve', 'sleeveless', 'footwear',
        'headwear', 'mask', 'helmet', 'headband', 'hairband', 'hair_ornament',
        'hairclip', 'choker', 'ring', 'piercing', 'bandage', 'bandaid', 'hood',
        'cloak', 'robe', 'school_uniform', 'serafuku', 'sailor', 'blazer',
        'vest', 'cardigan', 'tank_top', 'crop_top', 'bodysuit', 'leotard',
        'gym_uniform', 'maid', 'nurse', 'cheerleader', 'santa', 'bunny',
        'cat_ears', 'dog_ears', 'animal_ears', 'tail', 'wings', 'halo', 'horns',
        'thighhighs', 'pantyhose', 'kneehighs', 'sandals', 'slippers',
        'high_heels', 'loafers', 'sneakers', 'mary_janes', 'geta', 'zouri',
        'legwear', 'leg_wear', 'miniskirt', 'pleated_skirt', 'long_skirt',
        'frilled', 'frills', 'lace', 'denim', 'leather', 'plaid', 'striped',
        'polka_dot', 'floral_print', 'see-through', 'transparent', 'sheer',
        'oversized', 'baggy', 'tight', 'skintight', 'skin_tight', 'bodystocking',
        'bloomers', 'buruma', 'camisole', 'tube_top', 'halterneck', 'strapless',
        'off_shoulder', 'bare_shoulders', 'bare_back', 'bare_legs', 'barefoot',
        'bare_arms', 'open_clothes', 'open_shirt', 'open_jacket', 'unbuttoned',
        'torn_clothes', 'torn', 'fishnets', 'garter', 'thigh_strap', 'leg_garter',
        'hair_ribbon', 'hair_bow', 'hair_flower', 'hair_ornament', 'jewelry',
        'brooch', 'pendant', 'anklet', 'navel_piercing', 'ear_piercing',
    ],
    'pose': [
        'standing', 'sitting', 'lying', 'looking', 'walking', 'running',
        'jumping', 'leaning', 'arms', 'hands', 'legs', 'crossed', 'pose',
        'kneeling', 'crouching', 'bending', 'reaching', 'holding', 'grabbing',
        'pointing', 'waving', 'dancing', 'fighting', 'stretching', 'resting',
        'sleeping', 'squatting', 'spread', 'together', 'raised', 'lowered',
        'behind', 'front', 'side', 'back', 'from_behind', 'from_above',
        'from_below', 'close-up', 'full_body', 'upper_body', 'lower_body',
        'profile', 'turning', 'facing', 'away', 'towards', 'dynamic', 'action',
        'arms_up', 'arms_behind_back', 'arms_behind_head', 'arms_at_sides',
        'hands_up', 'hands_on_hips', 'hand_up', 'hand_on_own_hip',
        'hand_on_own_chest', 'hand_on_own_face', 'hand_on_own_head',
        'legs_up', 'leg_up', 'legs_apart', 'legs_together', 'spread_legs',
        'crossed_legs', 'crossed_arms', 'on_back', 'on_stomach', 'on_side',
        'on_bed', 'on_chair', 'on_floor', 'on_ground', 'on_one_knee',
        'knee_up', 'knees_up', 'sitting_on', 'lying_on', 'standing_on',
        'reclining', 'straddling', 'all_fours', ' upside-down', 'bent_over',
        'arching', 'arched_back', 'contrapposto', 'dutch_angle', 'cowboy_shot',
        'wide_shot', 'full_body', 'portrait', 'close-up', 'head_out_of_frame',
        'feet_out_of_frame', 'out_of_frame', 'from_side', 'sideways',
    ],
    'expression': [
        'smile', 'laughing', 'crying', 'angry', 'sad', 'blush', 'tears', 'grin',
        'frown', 'pout', 'tongue', 'open_mouth', 'closed_eyes', 'looking_at_viewer',
        'looking_away', 'looking_up', 'looking_down', 'looking_back', 'wink',
        'glare', 'stare', 'expression', 'happy', 'upset', 'surprised', 'shocked',
        'scared', 'nervous', 'embarrassed', 'serious', 'sleepy', 'bored',
        'screaming', 'yelling', 'sighing', 'pouting', 'gritting', 'biting',
        'licking', 'eating', 'drinking', 'kissing', 'blowing', 'whispering',
        'smirk', 'smug', 'annoyed', 'angry', 'ahegao', 'naughty_face',
        'expressionless', 'empty_eyes', 'blank_eyes', 'half-closed_eyes',
        'rolling_eyes', 'glowing_eyes', 'sparkling_eyes', 'tearing_up',
        'sweat', 'sweatdrop', 'nosebleed', 'drooling', 'saliva', 'fang',
        'teeth', 'clenched_teeth', 'sharp_teeth', 'parted_lips', 'licking_lips',
        'tongue_out', ':d', ':p', ':q', ':3', ':<', ':>', ':)', '^_^',
        '>_<', '@_@', 'o_o', '0_0', '=_=', '|_|', '...', '!', '?',
        'happy', 'sad', 'embarrassed', 'nervous', 'surprised', 'shocked',
        'angry', 'annoyed', 'sleepy', 'tired', 'serious', 'expressionless',
    ],
}


def _classify_general_tag(tag_name: str) -> str:
    """根据标签名中的关键词将 general 标签细分为子类别。"""
    name_lower = tag_name.lower()
    for subcat, keywords in _SUBCATEGORY_RULES.items():
        for kw in keywords:
            if kw in name_lower:
                return subcat
    return 'general'


def reverse_prompt(image: Image.Image,
                   threshold: float = 0.35,
                   character_threshold: float = None,
                   general_threshold: float = None,
                   max_tags: int = 9999) -> dict:
    """
    对一张图片执行标签反推。

    Args:
        image: PIL Image 对象
        threshold: 通用标签置信度阈值（默认 0.35，与官方一致）
        character_threshold: 角色标签阈值（默认 0.85，与官方一致）
        general_threshold: 通用标签阈值（默认等于 threshold）
        max_tags: 最大返回标签数（默认 9999，即不限制）

    Returns:
        dict: {
            'rating': [...],
            'characters': [...],
            'background': [...],   # 背景类标签
            'clothing': [...],     # 服装类标签
            'pose': [...],         # 姿势类标签
            'expression': [...],   # 表情类标签
            'general': [...],      # 其他通用标签
            'all_tags': [...],     # 全部标签（不含 rating）
            'all_tags_string': str,
            'tag_count': int,
        }
    """
    if character_threshold is None:
        character_threshold = 0.85  # 与官方 WD14 Tagger 一致
    if general_threshold is None:
        general_threshold = threshold
    _load_model()

    # 预处理
    input_tensor = preprocess_image(image)

    # 推理
    input_name = _ort_session.get_inputs()[0].name
    output_name = _ort_session.get_outputs()[0].name
    outputs = _ort_session.run([output_name], {input_name: input_tensor})
    probs = outputs[0][0]  # shape (num_tags,) — 模型输出已经是 sigmoid 概率值

    # ---- 收集角色标签（category=4）----
    character_tags = []
    for idx in _character_indexes:
        p = float(probs[idx])
        if p >= character_threshold:
            tag_id, name, category = _tag_names[idx]
            character_tags.append({
                'tag': name,
                'name_zh': translate_tag(name),
                'confidence': round(p, 4),
                'category': 'character',
                'count': _tag_counts[idx],
            })

    # ---- 收集通用标签（category=0）并细分类别 ----
    raw_general = []
    for idx in _general_indexes:
        p = float(probs[idx])
        if p >= general_threshold:
            tag_id, name, category = _tag_names[idx]
            raw_general.append({
                'tag': name,
                'name_zh': translate_tag(name),
                'confidence': round(p, 4),
                'count': _tag_counts[idx],
            })

    # 按置信度+count排序：置信度优先，同等置信度按Danbooru热度降序
    character_tags.sort(key=lambda x: (x['confidence'], x['count']), reverse=True)
    raw_general.sort(key=lambda x: (x['confidence'], x['count']), reverse=True)

    # ---- 合并取 top max_tags ----
    # 角色 + 通用标签合并后按 (置信度, count) 排序取前 max_tags 个
    all_pool = character_tags + raw_general
    all_pool.sort(key=lambda x: (x['confidence'], x['count']), reverse=True)
    top_pool = all_pool[:max_tags]

    # 分离回角色和通用
    character_tags = [t for t in top_pool if t.get('category') == 'character']
    top_general = [t for t in top_pool if t.get('category') != 'character']

    # 对通用标签做语义细分
    background_tags = []
    clothing_tags = []
    pose_tags = []
    expression_tags = []
    other_tags = []

    for t in top_general:
        sub = _classify_general_tag(t['tag'])
        t['category'] = sub
        if sub == 'background':
            background_tags.append(t)
        elif sub == 'clothing':
            clothing_tags.append(t)
        elif sub == 'pose':
            pose_tags.append(t)
        elif sub == 'expression':
            expression_tags.append(t)
        else:
            other_tags.append(t)

    # ---- 收集 rating 标签（category=9，始终全部返回）----
    rating_tags = []
    for idx in _rating_indexes:
        p = float(probs[idx])
        tag_id, name, category = _tag_names[idx]
        rating_tags.append({
            'tag': name,
            'name_zh': translate_tag(name),
            'confidence': round(p, 4),
            'category': 'rating',
        })
    rating_tags.sort(key=lambda x: x['confidence'], reverse=True)

    # ---- 合并用于提示词的标签串 ----
    all_tags = character_tags + top_general
    tag_strings = [t['tag'].replace('_', ' ') for t in all_tags]

    return {
        'rating': rating_tags,
        'characters': character_tags,
        'background': background_tags,
        'clothing': clothing_tags,
        'pose': pose_tags,
        'expression': expression_tags,
        'general': other_tags,
        'all_tags': all_tags,
        'all_tags_string': ', '.join(tag_strings),
        'tag_count': len(all_tags),
    }


def is_model_ready() -> bool:
    """检查模型是否已就绪。"""
    model_path, tags_path = _get_model_paths()
    return os.path.exists(model_path) and os.path.exists(tags_path)
