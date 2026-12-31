import os
import xml.etree.ElementTree as ET
import json
from typing import Any, Dict, Union
from .converter import ValueConverter
from .cleaner import XmlCleaner, clean_game_description

class XmlParser:
    '''
    递归 XML 解析器。
    将清洗后的 XML 结构转化为嵌套的 Python 字典，以便生成 JSON。
    针对游戏特有的 <obj> 标签（内嵌 JSON 格式字符串）做了特殊适配。
    '''

    @staticmethod
    def parse_leaf(element: ET.Element, clean_desc: bool = False) -> Any:
        '''
        通用叶子/属性节点转换（供 body/equip/things 等处理器复用，保持原 process_element 语义）：
        1. 仅有属性：返回属性键值字典；
        2. 有属性且有文本：属性字典外加 'value' 键保存文本转换值；
        3. 无属性有文本：返回文本转换值（clean_desc=True 且标签为 description 时用 clean_game_description 清洗）；
        4. 其余情况：返回 None。
        '''
        if element.attrib and not element.text and not len(element):
            return {k: ValueConverter.to_smart_value(v, k) for k, v in element.attrib.items()}
        if element.attrib:
            obj = {k: ValueConverter.to_smart_value(v, k) for k, v in element.attrib.items()}
            if element.text and element.text.strip():
                obj['value'] = ValueConverter.to_smart_value(element.text.strip(), element.tag)
            return obj
        if element.text and element.text.strip():
            text = element.text.strip()
            if clean_desc and element.tag == 'description':
                return clean_game_description(text)
            return ValueConverter.to_smart_value(text, element.tag)
        return None

    @staticmethod
    def to_dict(element: ET.Element) -> Any:
        '''
        深度优先递归解析 XML 节点。
        
        逻辑说明:
            1. 特殊处理 <obj> 标签：部分数据加密或以 JSON 字符串形式存在于标签文本中，直接解析。
            2. 属性处理：将节点的所有 Attributes 转化为字典键值对。
            3. 列表化处理：如果同级下出现多个重名标签，自动将其转化为列表。
            4. 纯文本处理：如果节点既无属性也无子节点，则直接返回其转换后的 Text。
        '''
        # 处理特殊标签 <obj>，通常其文本是 "{key:value}" 格式
        if element.tag == 'obj' and element.text:
            try:
                return json.loads(f"{{{element.text.strip()}}}")
            except:
                pass

        node_dict = {}

        # 处理当前节点的属性 (Attributes)
        if element.attrib:
            for k, v in element.attrib.items():
                node_dict[k] = ValueConverter.to_smart_value(v, k)

        # 递归处理子节点
        for child in element:
            child_data = XmlParser.to_dict(child)
            tag = child.tag
            
            if tag not in node_dict:
                # 第一次遇到该标签，直接赋值
                node_dict[tag] = child_data
            else:
                # 已经存在该标签，说明需要转化为列表存储 (List)
                if not isinstance(node_dict[tag], list):
                    node_dict[tag] = [node_dict[tag]]
                node_dict[tag].append(child_data)

        # 处理节点自身的文本内容 (Text)
        if element.text and element.text.strip():
            text_val = ValueConverter.to_smart_value(element.text.strip(), element.tag)
            if not node_dict:
                # 如果没有子项和属性，直接返回文本值，不再嵌套字典
                return text_val
            node_dict['_text'] = text_val

        return node_dict if node_dict else None

def iter_clean_xml_roots(xml_dir: str):
    '''
    遍历 xml_dir 下所有未屏蔽的 .bin 文件，读取后经 XmlCleaner 清洗并解析为 Element 根节点。
    产出 (文件名, root_element)。单个文件读取/清洗/XML 解析失败时打印错误并继续处理后续文件。
    '''
    from config import is_skipped_xml

    for root, _, files in os.walk(xml_dir):
        for file in files:
            if not file.endswith('.bin') or is_skipped_xml(file):
                continue
            try:
                with open(os.path.join(root, file), 'r', encoding='utf-8') as f:
                    clean_xml = XmlCleaner.clean(f.read())
                root_el = ET.fromstring(clean_xml)
                yield file, root_el
            except Exception as e:
                print(f"  [!] 错误文件 {file}: {e}")


def extract_father_attrs(father: ET.Element, fallback_type: bool = True) -> Dict[str, Any]:
    '''
    提取 father 标签属性为实体可继承的字典：
    - name → father，cnName → fatherCnName，其余属性走 ValueConverter.to_smart_value；
    - fallback_type=True 时 father_name 允许回退取 type 属性或 'unknown'；
      fallback_type=False 时只取 name（things 等不允许回退的处理器使用）；
    - 若 'father' 缺失则兜底为 father_name。
    '''
    if fallback_type:
        father_name = father.get('name') or father.get('type') or 'unknown'
    else:
        father_name = father.attrib.get('name')

    father_attrs = {}
    for k, v in father.attrib.items():
        if k == 'name':
            father_attrs['father'] = v
        elif k == 'cnName':
            father_attrs['fatherCnName'] = v
        else:
            father_attrs[k] = ValueConverter.to_smart_value(v, k)

    if 'father' not in father_attrs and father_name:
        father_attrs['father'] = father_name
    return father_attrs
