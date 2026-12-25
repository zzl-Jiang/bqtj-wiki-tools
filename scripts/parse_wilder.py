"""
爆枪突击秘境（Wilder）数据处理器

从 wilderClass 提取秘境首领定义，全量保留 XML 属性，合并输出单个 wilderLevel.json。
数据结构：<father name/cnName> → <body>（首领）→ <drop>（含 gift 子标签）
"""
import os
import json
import glob as glob_module
import datetime
import xml.etree.ElementTree as ET
from core import XmlCleaner, ValueConverter, clean_str
from config import is_skipped_xml

# --- 配置 ---
XML_DIR = './xml'
OUTPUT_DIR = './data/others/wilder'


def _find_xml(pattern):
    """按文件名片段定位 XML（自动排除屏蔽文件）"""
    for path in glob_module.glob(os.path.join(XML_DIR, pattern)):
        if not is_skipped_xml(os.path.basename(path)):
            return path
    return None


def parse_gift_text(gift_str):
    """解析 gift 文本（格式: type;name;num）"""
    if not gift_str or not gift_str.strip():
        return None
    parts = [p.strip() for p in gift_str.strip().split(';')]
    if len(parts) < 2:
        return None
    obj = {'type': parts[0]}
    if len(parts) >= 2:
        obj['name'] = parts[1]
    if len(parts) >= 3:
        obj['num'] = ValueConverter.to_smart_value(parts[2], 'num')
    return obj


def _attrs_to_dict(node):
    """把节点全部属性按智能类型转换后返回"""
    result = {}
    for k, v in node.attrib.items():
        if k == 'name':
            result['name'] = v
        elif k == 'cnName':
            result['cnName'] = clean_str(v)
        else:
            result[k] = ValueConverter.to_smart_value(v, k)
    return result


def parse_drop_node(drop_node):
    """解析 <drop> 节点：保留全部属性 + 所有 gift"""
    drop = _attrs_to_dict(drop_node)

    gifts = []
    for gift_node in drop_node.findall('gift'):
        parsed = parse_gift_text(gift_node.text)
        if parsed:
            gifts.append(parsed)

    if len(gifts) == 1:
        drop['gift'] = gifts[0]
    elif gifts:
        drop['gifts'] = gifts

    return drop


def parse_body_node(body_node, father_name, father_cn):
    """解析 <body> 节点：保留全部属性 + 全部 drop"""
    body = _attrs_to_dict(body_node)
    body['father'] = father_name
    body['fatherCnName'] = father_cn

    drops = [parse_drop_node(d) for d in body_node.findall('drop')]
    if drops:
        body['drops'] = drops

    return body


def run_wilder_processor():
    """全自动秘境处理器：提取 father/body/drop → 合并输出 wilderLevel.json"""
    print(f"开始处理秘境数据: {XML_DIR}")
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    wilder_file = _find_xml('*wilderClass*')
    father_groups = []

    if wilder_file:
        with open(wilder_file, 'r', encoding='utf-8') as f:
            clean_xml = XmlCleaner.clean(f.read())
        root_el = ET.fromstring(clean_xml)

        for father in root_el.findall('.//father'):
            father_name = father.get('name', '')
            father_cn = clean_str(father.get('cnName', ''))

            father_entry = {"@name": father_name, "@cnName": father_cn}
            # father 上的其他属性（如 info / sortIndex）一并带上
            for k, v in father.attrib.items():
                if k not in ('name', 'cnName'):
                    father_entry[k] = ValueConverter.to_smart_value(v, k)

            items = []
            for body_node in father.findall('body'):
                body = parse_body_node(body_node, father_name, father_cn)
                if body.get('name'):
                    items.append(body)

            father_entry['item'] = items
            father_groups.append(father_entry)

    wilder_json = {"data": {"father": father_groups}}
    wilder_path = os.path.join(OUTPUT_DIR, 'wilderLevel.json')
    with open(wilder_path, 'w', encoding='utf-8') as f:
        json.dump(wilder_json, f, ensure_ascii=False, indent=2)

    total_boss = sum(len(g['item']) for g in father_groups)
    total_drop = sum(len(i.get('drops', [])) for g in father_groups for i in g['item'])
    print(f"wilderLevel JSON: {wilder_path} "
          f"({len(father_groups)} 个区域 / {total_boss} 个首领 / {total_drop} 条掉落)")

    # ======== 报告 ========
    report = []
    report.append("=" * 50)
    report.append(f" 爆枪突击秘境数据处理报告 - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    report.append("=" * 50)
    report.append(f"\n[总体概况]")
    report.append(f" 区域数: {len(father_groups)} 个")
    report.append(f" 首领数: {total_boss} 个")
    report.append(f" 掉落条目: {total_drop} 条")

    report.append("\n[区域统计]")
    for g in father_groups:
        report.append(f" - {g['@name']:12} ({g['@cnName']}): {len(g['item'])} 个首领")

    report.append("\n[首领列表]")
    for g in father_groups:
        for it in g['item']:
            report.append(f" - [{g['@cnName']}] {it.get('name', '?'):20} "
                          f"({it.get('cnName', '')}): {len(it.get('drops', []))} 条掉落")

    report.append("\n[异常数据检测]")
    missing_cn = [it.get('name') for g in father_groups for it in g['item'] if not it.get('cnName')]
    if missing_cn:
        report.append(f" [X] 缺少中文名的首领 ({len(missing_cn)}个): {', '.join(missing_cn)}")
    else:
        report.append(" [OK] 所有首领均包含中文名。")

    final_report = "\n".join(report)
    print(final_report)
    report_path = os.path.join(OUTPUT_DIR, '处理报告.txt')
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(final_report)
    print(f"\n[报告] 统计报告已保存至: {report_path}")

    print(f"\n处理完成！")


if __name__ == '__main__':
    run_wilder_processor()
