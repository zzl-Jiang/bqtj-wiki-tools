"""
爆枪突击称号（Head）数据处理器

从 headClass 提取称号定义，输出单个 head.json。
数据结构：<data> → <father name/cnName> → <head>（含 condition / addObjJson 子标签）
"""
import ast
import json
import os
import re
import glob as glob_module
import datetime
import xml.etree.ElementTree as ET
from core import XmlCleaner, ValueConverter, clean_str
from config import is_skipped_xml

# --- 配置 ---
XML_DIR = './xml'
OUTPUT_DIR = './data/others/head'


def _find_xml(pattern):
    """按文件名片段定位 XML（自动排除屏蔽文件）"""
    for path in glob_module.glob(os.path.join(XML_DIR, pattern)):
        if not is_skipped_xml(os.path.basename(path)):
            return path
    return None


def _unwrap_xml_cdata(content):
    """
    解包包裹 XML 元素的 CDATA 块。

    XmlCleaner 会整体删除 CDATA，但 headClass 中部分称号定义被 CDATA 包裹
    （如 specialSoldiersEver），属于正式数据，需保留。纯文本 CDATA 仍视为注释丢弃。
    """
    def _repl(match):
        inner = match.group(1)
        return inner if inner.strip().startswith('<') else ''

    return re.sub(r'<!\[CDATA\[(.*?)\]\]>', _repl, content, flags=re.DOTALL)


def parse_obj_literal(text):
    """解析 addObjJson 中的 Python 字典字面量（兼容 JSON 风格 true/false/null）"""
    if not text or not text.strip():
        return {}
    raw = text.strip()
    raw = re.sub(r'\btrue\b', 'True', raw)
    raw = re.sub(r'\bfalse\b', 'False', raw)
    raw = re.sub(r'\bnull\b', 'None', raw)
    try:
        return ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        return text.strip()


def parse_head_node(head_node, father_name, father_cn):
    """解析单个 <head> 节点"""
    entry = {'name': '', 'cnName': '', 'father': father_name, 'fatherCnName': father_cn}

    for k, v in head_node.attrib.items():
        if k == 'name':
            entry['name'] = v
        elif k == 'cnName':
            entry['cnName'] = clean_str(v)
        else:
            entry[k] = ValueConverter.to_smart_value(v, k)

    # <condition> 属性型
    condition_node = head_node.find('condition')
    if condition_node is not None and condition_node.attrib:
        entry['condition'] = {
            k: clean_str(v) if isinstance(v, str) else v
            for k, v in condition_node.attrib.items()
        }

    # <addObjJson> 单引号字典字面量
    obj_node = head_node.find('addObjJson')
    if obj_node is not None:
        entry['addObjJson'] = parse_obj_literal(obj_node.text)

    return entry


def run_head_processor():
    """全自动称号处理器"""
    print(f"开始处理称号数据: {XML_DIR}")
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    head_file = _find_xml('*headClass*')
    father_groups = []

    if head_file:
        with open(head_file, 'r', encoding='utf-8') as f:
            clean_xml = XmlCleaner.clean(_unwrap_xml_cdata(f.read()))
        root_el = ET.fromstring(clean_xml)

        for father in root_el.findall('.//father'):
            father_name = father.get('name', '')
            father_cn = clean_str(father.get('cnName', ''))

            items = []
            for head_node in father.findall('head'):
                entry = parse_head_node(head_node, father_name, father_cn)
                if entry.get('name'):
                    items.append(entry)

            if items:
                father_groups.append({
                    "@name": father_name,
                    "@cnName": father_cn,
                    "item": items,
                })

    head_json = {"data": {"father": father_groups}}
    head_path = os.path.join(OUTPUT_DIR, 'head.json')
    with open(head_path, 'w', encoding='utf-8') as f:
        json.dump(head_json, f, ensure_ascii=False, indent=2)

    total = sum(len(g['item']) for g in father_groups)
    print(f"head JSON: {head_path} ({len(father_groups)} 个分组 / {total} 个称号)")

    # ======== 2. headHonor（称号荣誉值档位） ========
    honor_file = _find_xml('*headHonorClass*')
    honor_list = []
    if honor_file:
        with open(honor_file, 'r', encoding='utf-8') as f:
            clean_xml = XmlCleaner.clean(f.read())
        root_el = ET.fromstring(clean_xml)

        for honor_node in root_el.findall('.//honor'):
            entry = {}
            for k, v in honor_node.attrib.items():
                if k == 'addObjJson':
                    entry['addObjJson'] = parse_obj_literal(v)
                else:
                    entry[k] = ValueConverter.to_smart_value(v, k)
            honor_list.append(entry)

    honor_json = {"data": {"father": honor_list}}
    honor_path = os.path.join(OUTPUT_DIR, 'headHonor.json')
    with open(honor_path, 'w', encoding='utf-8') as f:
        json.dump(honor_json, f, ensure_ascii=False, indent=2)
    print(f"headHonor JSON: {honor_path} ({len(honor_list)} 个档位)")

    # ======== 报告 ========
    report = []
    report.append("=" * 50)
    report.append(f" 爆枪突击称号数据处理报告 - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    report.append("=" * 50)
    report.append(f"\n[总体概况] 提取称号总数: {total} 个")

    report.append(f"           荣誉值档位: {len(honor_list)} 个")

    report.append("\n[分类统计 (Father)]")
    for g in father_groups:
        report.append(f" - {g['@name']:12} ({g['@cnName']}): {len(g['item'])} 个")

    report.append("\n[荣誉值档位]")
    for h in honor_list:
        report.append(f" - min={h.get('min')}: {h.get('addObjJson')}")

    report.append("\n[异常数据检测]")
    missing_cn = [i['name'] for g in father_groups for i in g['item'] if not i['cnName']]
    if missing_cn:
        report.append(f" [X] 缺少中文名的称号 ({len(missing_cn)}个): {', '.join(missing_cn)}")
    else:
        report.append(" [OK] 所有称号均包含中文名。")

    missing_obj = [i['name'] for g in father_groups for i in g['item'] if not i.get('addObjJson')]
    if missing_obj:
        report.append(f" [!] 缺少 addObjJson 的称号 ({len(missing_obj)}个): {', '.join(missing_obj)}")
    else:
        report.append(" [OK] 所有称号均包含 addObjJson。")

    final_report = "\n".join(report)
    print(final_report)
    report_path = os.path.join(OUTPUT_DIR, '处理报告.txt')
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(final_report)
    print(f"\n[报告] 统计报告已保存至: {report_path}")

    print(f"\n处理完成！")


if __name__ == '__main__':
    run_head_processor()
