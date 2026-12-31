"""
爆枪突击问答/额外奖励（askGift）数据处理器

从 askGiftClass.bin 提取奖励组定义，输出单个 askGift.json（纯 JSON，不生成 Excel）。

XML 结构：<data> → <normal>（分组容器）→ <one name/cnName>（奖励组）→ <gift>type;name;num</gift>
输出 Schema（顶层为对象 {}，以奖励组 name 为键，内层不重复写 name）：
{
  "askBaseGift": {
    "cnName": "答题原始奖励",
    "gift": [{"type": "things", "name": "skillStone", "num": 3}, ...]
  },
  ...
}
"""
import json
import os
import datetime

import xml.etree.ElementTree as ET

from core import XmlCleaner, ValueConverter
from config import is_skipped_xml

XML_DIR = './xml'
OUTPUT_DIR = './data/others/askgift'

GIFT_KEYS = ['type', 'name', 'num']


def find_askgift_files(xml_dir):
    """查找所有 askGiftClass.bin（按后缀精确匹配），过滤屏蔽列表，返回排序后的文件名列表。"""
    if not os.path.isdir(xml_dir):
        return []
    return sorted(
        f for f in os.listdir(xml_dir)
        if f.endswith('.bin') and f.endswith('askGiftClass.bin') and not is_skipped_xml(f)
    )


def parse_gift_text(gift_text):
    """解析分号分隔的 gift 文本（如 things;skillStone;3）。非标准三段格式时保留原始字符串。"""
    text = (gift_text or '').strip()
    if not text:
        return None
    parts = text.split(';')
    if len(parts) == 3:
        return {
            'type': parts[0].strip(),
            'name': parts[1].strip(),
            'num': ValueConverter.to_smart_value(parts[2].strip()),
        }
    return text


def run_askgift_processor():
    print('开始处理 askGift 奖励数据...')
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    files = find_askgift_files(XML_DIR)
    if not files:
        raise FileNotFoundError('未在 %s 下找到未屏蔽的 askGiftClass.bin 文件' % XML_DIR)

    result = {}
    duplicates = []
    non_gift_tags = []

    for fname in files:
        path = os.path.join(XML_DIR, fname)
        with open(path, 'r', encoding='utf-8') as f:
            clean_xml = XmlCleaner.clean(f.read())
        root = ET.fromstring(clean_xml)

        # 兼容 data → normal → one 两层容器，也兼容直接挂在根下的 one
        one_nodes = []
        for child in root:
            if child.tag == 'one':
                one_nodes.append(child)
            else:
                one_nodes.extend(child.findall('one'))

        for one in one_nodes:
            name = one.get('name')
            if not name:
                print('  [警告] 跳过缺少 name 属性的 one 节点')
                continue
            if name in result:
                duplicates.append(name)

            entry = {}
            for k, v in one.attrib.items():
                if k != 'name':
                    entry[k] = ValueConverter.to_smart_value(v, k)

            gifts = []
            for sub in one:
                if sub.tag == 'gift':
                    parsed = parse_gift_text(sub.text)
                    if parsed is not None:
                        gifts.append(parsed)
                else:
                    non_gift_tags.append('%s/%s' % (name, sub.tag))

            entry['gift'] = gifts
            result[name] = entry
            print('  解析奖励组：%s (%s)，礼物 %d 项' % (name, entry.get('cnName', ''), len(gifts)))

    out_path = os.path.join(OUTPUT_DIR, 'askGift.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print('已输出：%s（共 %d 个奖励组）' % (out_path, len(result)))

    report_lines = [
        '=' * 50,
        ' askGift 奖励数据处理报告 - %s' % datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        '=' * 50,
        '',
        '源文件：%s' % ', '.join(files),
        '输出文件：%s' % out_path,
        '对应上传 wiki 页面：Data:askGift.json',
        '奖励组总数：%d' % len(result),
    ]
    for k, v in result.items():
        report_lines.append('  - %-16s %-10s gift 项数 %d' % (k, v.get('cnName', ''), len(v['gift'])))
    report_lines.append('')
    report_lines.append('[重名检测] %s' % ('未发现重名' if not duplicates else '重名已覆盖：%s' % ', '.join(duplicates)))
    if non_gift_tags:
        report_lines.append('[提示] 存在非 gift 子标签未导出：%s' % ', '.join(non_gift_tags))

    report_text = '\n'.join(report_lines) + '\n'
    with open(os.path.join(OUTPUT_DIR, '处理报告.txt'), 'w', encoding='utf-8') as f:
        f.write(report_text)
    print('处理完成！共 %d 个奖励组' % len(result))
    return result


if __name__ == '__main__':
    run_askgift_processor()
