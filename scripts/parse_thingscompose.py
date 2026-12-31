"""
爆枪突击物品合成（thingsCompose）数据处理器

从 thingsComposeClass.bin 提取合成配方，输出单个 thingsCompose.json（纯 JSON，不生成 Excel）。

XML 结构：<data> → <things name/giftType/mustLv/all/week> → <must>（备选材料方案）→ <gift>
官方语义（对照 ThingsComposeDefine.as）：
- 产物为 giftType（缺省 "things"）+ ";" + name（默认数量 1），XML 中并无直属产物的 <gift>
- <must> 是可切换的多套备选材料方案，方案内所有 <gift> 为同套材料项，材料数量随合成份数倍增
输出 Schema（顶层为对象 {}，以配方 name 为键，内层不重复写 name）：
{
  "allBlackCash": {
    "must": [
      {"gift": [{"type": "things", "name": "skeletonWand_1", "num": 1}]}
    ]
  },
  ...
}
"""
import json
import os
import datetime
import xml.etree.ElementTree as ET

from core import XmlCleaner, ValueConverter, extract_gifts
from config import is_skipped_xml

XML_DIR = './xml'
OUTPUT_DIR = './data/others/thingscompose'


def run_thingscompose_processor():
    """提取物品合成配方并输出 thingsCompose.json，返回 {name: entry}"""
    print('开始处理物品合成（thingsCompose）数据...')
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    files = sorted(
        f for f in os.listdir(XML_DIR)
        if f.endswith('thingsComposeClass.bin') and not is_skipped_xml(f)
    ) if os.path.isdir(XML_DIR) else []
    if not files:
        raise FileNotFoundError('未在 %s 下找到未屏蔽的 thingsComposeClass.bin 文件' % XML_DIR)

    result = {}
    scheme_count = 0
    gift_count = 0

    for fname in files:
        with open(os.path.join(XML_DIR, fname), 'r', encoding='utf-8') as f:
            clean_xml = XmlCleaner.clean(f.read())
        root = ET.fromstring(clean_xml)

        for things_node in root.findall('things'):
            name = things_node.get('name')
            if not name:
                print('  [警告] 跳过缺少 name 属性的 things 节点')
                continue

            entry = {}
            for k, v in things_node.attrib.items():
                if k != 'name':
                    entry[k] = ValueConverter.to_smart_value(v, k)

            schemes = []
            for must_node in things_node.findall('must'):
                gifts = extract_gifts(must_node)
                if gifts:
                    schemes.append({'gift': gifts})
                    gift_count += len(gifts)
            if schemes:
                entry['must'] = schemes
                scheme_count += len(schemes)

            result[name] = entry

    out_path = os.path.join(OUTPUT_DIR, 'thingsCompose.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f'thingsCompose JSON: {out_path} ({len(result)} 个配方)')

    report = [
        '=' * 50,
        f" 爆枪突击物品合成处理报告 - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        '=' * 50,
        '',
        f'配方总数: {len(result)} 个',
        f'备选材料方案总数: {scheme_count} 套',
        f'材料 gift 总数: {gift_count} 条',
        f'无材料方案的配方数: {sum(1 for v in result.values() if not v.get("must"))} 个',
    ]
    final_report = '\n'.join(report) + '\n'
    with open(os.path.join(OUTPUT_DIR, '处理报告.txt'), 'w', encoding='utf-8') as f:
        f.write(final_report)
    print(final_report)

    print('处理完成！')
    return result


if __name__ == '__main__':
    run_thingscompose_processor()
