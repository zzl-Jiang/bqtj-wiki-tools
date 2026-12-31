"""
通用 gift（奖励）解析

- 只输出显式出现的字段，不填充默认值（默认值由下游消费方补全）
- 字段类型固定：num/pro/sp/showLv 为数值，tipB 为布尔，其余（含 color/lv）为字符串
- XML 属性后于文本叠加，显式属性（如 pro/showLv/cn）保留
- 统一挂载键名为 'gift'，值永远为数组（list[dict]）
"""

# 分号文本位置顺序（官方 GiftAddDefine.pro_arr2）
GIFT_TEXT_KEYS = [
    'type', 'name', 'num', 'color', 'lv', 'childType',
    'numExtra', 'tipB', 'dropName', 'pro', 'sp',
]

_NUMBER_KEYS = {'num', 'pro', 'sp', 'showLv'}


def _to_number(value):
    """转 int/float；无法解析为数字时保留原字符串"""
    try:
        num = float(value)
    except ValueError:
        return value
    return int(num) if num.is_integer() else num


def _convert_value(key, value):
    if key in _NUMBER_KEYS:
        return _to_number(value)
    if key == 'tipB':
        if value.lower() in ('true', '1'):
            return True
        if value.lower() in ('false', '0'):
            return False
    return value


def parse_gift_text(text, attrib=None):
    """解析分号文本为 gift 字典，可选叠加 XML 属性字典"""
    obj = {}
    text = (text or '').strip()
    if text:
        for i, part in enumerate(text.split(';')):
            if i >= len(GIFT_TEXT_KEYS):
                break
            part = part.strip()
            if part:
                key = GIFT_TEXT_KEYS[i]
                obj[key] = _convert_value(key, part)
    if attrib:
        for k, v in attrib.items():
            v = v.strip()
            if v:
                obj[k] = _convert_value(k, v)
    return obj


def parse_gift_element(gift_el):
    """解析单个 <gift> 元素（分号文本 + XML 属性）"""
    return parse_gift_text(gift_el.text, gift_el.attrib)


def extract_gifts(parent_el):
    """提取 parent_el 下所有非空 <gift> 子标签，返回 dict 列表"""
    gifts = []
    for child in parent_el.findall('gift'):
        obj = parse_gift_element(child)
        if obj:
            gifts.append(obj)
    return gifts
