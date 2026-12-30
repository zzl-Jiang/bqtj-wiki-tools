"""
商城数据处理脚本

当前商城：
  直接读取仓库 xml/ 下当前版本各商店 XML，去掉 data/father 外层包装和键名 '@'，
  并去掉外层 labelArr、拍平 type 分组层使所有商品直接归入 goods 列表，同时剔除商品上的 otherArr / propId / chooseNumB，
  把全部启用商店聚合成一个「顶层列表 JSON」，按时间戳命名输出到 data/others/shop/ShopData_YYYYMMDD_HHMMSS.json（不覆盖历史批次）：
    - 顶层为列表 [ ... ]，每个元素是一个商店块（含 name / cnName / priceType / goods 等字段，goods 为统一商品数组）
    - 纯数字转 int / float，其余字符串原样保留；剔除 XML 注释与 CDATA（即游戏当前屏蔽项）

历史商城：
  读取 history/shop/ 已入库的历史精简快照，输出带时间戳的 ShopHistory_YYYYMMDD_HHMMSS.json 到 data/others/shop/：
    - 顶层是按 priceType 货币分类的对象 {"money": [...], "demBall": [...], ...}，同 priceType 记录归在一起；
    - 组内所有记录共享该 priceType（不再在记录内重复写 priceType 字段），每条只保留：
      name(物品英文名)、price，可选 discount / endTime，以及 versions 官方版本号区间字符串（如 "26.12-27.5;30.1-31.0"）。
    - 仅按价格/折扣/截止时间区分组内变体，限购数或页签微调不拆新记录；CDATA 屏蔽商品不导出（原始快照中仍保留）。

运行：
  python scripts/parse_shop.py
  （或随 python scripts/mixed.py 全量自动运行）
"""
import os
import re
import json
import datetime
import xml.etree.ElementTree as ET

from core import XmlCleaner, clean_str
from config import is_skipped_xml
from config.shop_map import SHOP_SOURCES, SHOP_OUTPUT

XML_DIR = './xml'
HISTORY_DIR = './history/shop'
OUTPUT_DIR = './data/others/shop'

# 容器标签统一转为列表（Lua 端可直接 ipairs，无单对象/数组歧义）
LIST_TAGS = {'father', 'type', 'goods'}


# ------------------------- 当前 XML 转列表聚合 JSON -------------------------

def _simple_value(text):
    """与参考项目 toJSON.py 一致的保守类型转换：仅把纯数字/小数转 int/float。"""
    if not isinstance(text, str):
        return text
    v = clean_str(text)
    if not v:
        return v
    try:
        return int(v)
    except ValueError:
        try:
            return float(v)
        except ValueError:
            return v


def xml_element_to_dict(elem):
    """将 Element 转为字典：属性与标签用原名；若属性与子标签同名（如 type），属性键记为 _type 避免冲突。"""
    child_tags = set(c.tag for c in elem)
    out = {}
    for k, v in elem.attrib.items():
        key = k if k not in child_tags else ('_' + k)
        out[key] = _simple_value(v)

    child_seen = {}
    for child in elem:
        tag = child.tag
        if len(child) == 0 and not child.attrib:
            val = _simple_value(child.text or '')
        else:
            val = xml_element_to_dict(child)

        if tag in LIST_TAGS:
            out.setdefault(tag, []).append(val)
        else:
            cnt = child_seen.get(tag, 0)
            child_seen[tag] = cnt + 1
            if cnt == 0:
                out[tag] = val
            elif cnt == 1:
                out[tag] = [out[tag], val]
            else:
                out[tag].append(val)
    return out


def convert_xml_file_to_fathers(xml_path):
    """解析单个商店 XML，返回去掉 data 外层后的 father 列表。"""
    with open(xml_path, 'r', encoding='utf-8') as f:
        clean_text = XmlCleaner.clean(f.read())
    root = ET.fromstring(clean_text)
    d = xml_element_to_dict(root)
    fathers = d.get('father', [])
    if isinstance(fathers, dict):
        return [fathers]
    return fathers


def _simplify_shop_block(father):
    """
    商店块精简：
    1. 去掉 labelArr 与 type 分组层（商品并入统一 goods），剔除商品上的 otherArr / propId / chooseNumB；
    2. 若该商店所有商品生效 priceType（商品自身优先，否则商店默认）都等于商店默认 priceType，
       则删去商品上重复的 priceType（Lua 统一用 g.priceType or shop.priceType 取值即可）。
    """
    out = {k: v for k, v in father.items() if k not in ('labelArr', 'type', 'goods') and not k.startswith('_')}
    goods = list(father.get('goods', []))
    for t in father.get('type', []):
        goods.extend(t.get('goods', []))

    cleaned = [
        {k: v for k, v in g.items() if k not in ('otherArr', 'propId', 'chooseNumB')}
        for g in goods
    ]

    shop_pt = out.get('priceType')
    if shop_pt is not None and all((g.get('priceType') or shop_pt) == shop_pt for g in cleaned):
        for g in cleaned:
            g.pop('priceType', None)

    out['goods'] = cleaned
    return out


# ------------------------- 历史聚合辅助 -------------------------

_DATE_RE = re.compile(r'^(\d{4})-(\d{1,2})-(\d{1,2})$')


def _normalize_date(val):
    if not isinstance(val, str):
        return val
    m = _DATE_RE.match(val.strip())
    if m:
        return '%04d-%02d-%02d' % (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return val


def _history_variant_of(rec):
    """从历史快照记录中提取 (分组priceType, 组内变体key, 不含priceType的记录字典)。"""
    s_name = clean_str(rec['name']) if isinstance(rec.get('name'), str) else None
    s_dl = clean_str(rec['defineLabel']) if isinstance(rec.get('defineLabel'), str) else None
    item_name = s_dl if (s_dl and s_dl.strip()) else s_name
    pt = rec.get('priceType') or rec.get('_fatherPriceType')
    pt_key = str(pt) if pt else ''

    d = {
        'name': item_name,
        'price': rec.get('price'),
    }
    if rec.get('discount') is not None:
        d['discount'] = rec.get('discount')
    if rec.get('endTime'):
        d['endTime'] = _normalize_date(clean_str(rec['endTime']))

    key = tuple(d.get(k) for k in ('name', 'price', 'discount', 'endTime'))
    return pt_key, key, d


def _version_major_tens(v):
    """解析版本号的大版本号与小版本十分位（即 '33.31' 的倒数第二位数字 3；'9.8' 视作 '9.80' 十分位为 8）。"""
    s = str(v or '')
    parts = s.split('.', 1)
    major = int(parts[0]) if parts[0].isdigit() else -1
    dec = parts[1] if len(parts) > 1 else ''
    tens = int(dec[0]) if dec and dec[0].isdigit() else 0
    return major, tens


def _versions_adjacent(v1, v2):
    """
    版本是否相邻：
      - 同一大版本：十分位（倒数第二位）相差不超过 1（如 33.31 与 33.40 / 33.22 相邻）；
      - 跨大版本交界：次版本从 9 进到下一版 0 也算相邻（如 28.9 与 29.0、35.91 与 36.0）。
    """
    m1, t1 = _version_major_tens(v1)
    m2, t2 = _version_major_tens(v2)
    if m1 < 0 or m2 < 0:
        return False
    if m1 == m2:
        return abs(t1 - t2) <= 1
    if m2 == m1 + 1 and t1 == 9 and t2 == 0:
        return True
    if m1 == m2 + 1 and t2 == 9 and t1 == 0:
        return True
    return False


def _positions_to_version_ranges_str(positions, build_order, ver_of):
    """
    严格按「相邻版本都有数据才连区间，否则只记单独版本」生成字符串：
      1. 必须在 build_order 中位置相邻（中间没有未收录的抽样缺口）；
      2. 相邻两个位置的官方版本号满足 _versions_adjacent（同大版本十分位相差 <= 1，或跨大版本 9->0 交界）。
    满足条件才连成 'v1-v2'；不满足的单点只写 'v'，多段之间用 ';' 分隔。
    """
    ps = sorted(positions)
    spans = []
    for p in ps:
        can_merge = False
        if spans and p == spans[-1][1] + 1:
            prev_build = build_order[p - 1]
            cur_build = build_order[p]
            v1 = ver_of.get(prev_build)
            v2 = ver_of.get(cur_build)
            if v1 and v2 and _versions_adjacent(v1, v2):
                can_merge = True
        if can_merge:
            spans[-1][1] = p
        else:
            spans.append([p, p])

    parts = []
    for a, b in spans:
        va = ver_of.get(build_order[a]) or str(build_order[a])
        vb = ver_of.get(build_order[b]) or str(build_order[b])
        parts.append(va if a == b or va == vb else '%s-%s' % (va, vb))
    return ';'.join(parts)


def _write_json(path, payload):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return os.path.getsize(path) / 1024.0


def build_history_variants():
    """返回按 priceType 分类的对象 {priceType: [记录(name/price/versions 等)]}。"""
    index_path = os.path.join(HISTORY_DIR, 'index.json')
    if not os.path.isfile(index_path):
        return None, None

    with open(index_path, 'r', encoding='utf-8') as f:
        index = json.load(f)

    all_builds = [int(b) for b in index['buildOrder']]
    min_build = int(SHOP_OUTPUT.get('historyMinBuild', 0))
    # 只采用 min_build（默认 2702 即版本 27.02）及以后的数据参与历史区间统计
    build_order = [b for b in all_builds if b >= min_build]
    ver_of = {b: index['builds'][str(b)].get('versionNumber') for b in build_order}
    export_src_keys = [k for k, info in SHOP_SOURCES.items() if info.get('wikiExport')]

    snap_cache = {}

    def load_snap(fname):
        if fname not in snap_cache:
            with open(os.path.join(HISTORY_DIR, 'snapshots', fname), 'r', encoding='utf-8') as f:
                snap_cache[fname] = json.load(f)
        return snap_cache[fname]

    # 按商店 label 分桶，每桶内再按价格方案 key 合并出现版本
    buckets = {}
    raw_occurrences = 0
    for pos, b in enumerate(build_order):
        entry = index['builds'][str(b)]
        for src_key in export_src_keys:
            fname = entry['sources'].get(src_key)
            if not fname:
                continue
            for r in load_snap(fname)['items']:
                if r.get('_fromCData'):
                    continue
                raw_occurrences += 1
                key_data = _history_variant_of(r)
                pt_key, key, d = key_data
                groups = buckets.setdefault(pt_key, {})
                if key not in groups:
                    groups[key] = {'d': d, 'pos': {pos}}
                else:
                    groups[key]['pos'].add(pos)

    out = {}
    all_names = set()
    for pt_key in sorted(buckets.keys(), key=lambda l: json.dumps(l, ensure_ascii=False)):
        out_key = pt_key if pt_key else 'unknown'
        groups = buckets[pt_key]
        recs = []
        for key in sorted(groups.keys(), key=lambda t: json.dumps(t, ensure_ascii=False)):
            grp = groups[key]
            rec = dict(grp['d'])
            rec['versions'] = _positions_to_version_ranges_str(grp['pos'], build_order, ver_of)
            if rec.get('name'):
                all_names.add(rec['name'])
            recs.append(rec)
        out[out_key] = recs

    total_records = sum(len(v) for v in out.values())
    stats = {
        'build_count': len(build_order),
        'first_version': ver_of[build_order[0]] if build_order else '-',
        'group_count': len(out),
        'variant_count': total_records,
        'distinct_items': len(all_names),
        'raw_occurrences': raw_occurrences,
        'missing_pt_records': len(out.get('unknown', [])),
    }
    return out, stats


# ------------------------- 主入口 -------------------------

def run_shop_processor(timestamp=None):
    print('开始处理商城数据...')
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    ts = timestamp or datetime.datetime.now().strftime('%Y%m%d_%H%M%S')

    # 清理早期遗留的不带时间戳固定文件（避免残留文件干扰 mixed.py 快照对比）
    for legacy_name in ('ShopData.json', 'ShopHistory.json'):
        legacy_path = os.path.join(OUTPUT_DIR, legacy_name)
        if os.path.isfile(legacy_path):
            os.remove(legacy_path)
            print('已清理旧版固定文件名：%s' % legacy_path)

    # 1. 当前商城：以商店 name 为键聚合为顶层对象 JSON（满足灰机要求顶层 {}；键即 name，块内去重 name）
    summary_dict = {}
    per_source_goods = {}
    missing_sources = []

    for src_key, info in SHOP_SOURCES.items():
        if not info.get('wikiExport'):
            continue
        suffix = info['suffix']
        matches = sorted(f for f in os.listdir(XML_DIR)
                         if f.endswith('.bin') and f.endswith(suffix) and not is_skipped_xml(f)) if os.path.isdir(XML_DIR) else []
        if not matches:
            missing_sources.append(src_key)
            continue
        fathers = convert_xml_file_to_fathers(os.path.join(XML_DIR, matches[0]))
        simplified = [_simplify_shop_block(f) for f in fathers]
        for block in simplified:
            bname = block.get('name')
            if not bname or bname in summary_dict:
                raise ValueError('当前商城商店块 name 缺失或重复（%s，来源 %s），无法作为对象键' % (bname, src_key))
            summary_dict[bname] = {k: v for k, v in block.items() if k != 'name'}
        per_source_goods[src_key] = sum(len(b['goods']) for b in simplified)

    cur_prefix = SHOP_OUTPUT.get('currentFilePrefix', 'ShopData')
    his_prefix = SHOP_OUTPUT.get('historyFilePrefix', 'ShopHistory')
    current_path = os.path.join(OUTPUT_DIR, '%s_%s.json' % (cur_prefix, ts))
    current_kb = _write_json(current_path, summary_dict)
    total_current_goods = sum(per_source_goods.values())

    # 2. 历史商城聚合（带时间戳）
    history_path = os.path.join(OUTPUT_DIR, '%s_%s.json' % (his_prefix, ts))
    history_payload, hstats = build_history_variants()
    history_kb = 0.0
    if history_payload is not None:
        history_kb = _write_json(history_path, history_payload)
    else:
        history_path = None

    # 报告
    lines = [
        '=' * 56,
        ' 爆枪突击商城数据处理报告 - %s' % datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        '=' * 56,
        '',
        '[当前商城] 聚合对象 JSON（顶层按 name 作键的对象 {}，块内不含重复 name；带时间戳不覆盖旧文件）：%s' % current_path,
        '  对应上传 wiki 页面：Data:%s.json（上传后本地这份文件可留档备份）' % cur_prefix,
        '  商店数量：%d，商品总件数：%d，文件大小：%.1f KB' % (len(summary_dict), total_current_goods, current_kb),
        '  各来源商品数：',
    ]
    for src_key, cnt in per_source_goods.items():
        lines.append('    - %-20s %5d  (%s)' % (src_key, cnt, SHOP_SOURCES[src_key]['label']))
    if missing_sources:
        lines.append('  当前 xml/ 未找到（该版本可能无此商店）的来源：%s' % missing_sources)
    lines.append('')
    if history_path is not None and hstats is not None:
        lines += [
            '[历史商城] 按 priceType 分类聚合 JSON：%s' % history_path,
            '  对应上传 wiki 页面：Data:%s.json' % his_prefix,
            '  覆盖历史构建数：%d（起始版本 %s，更早数据已按配置排除），priceType 分类数：%d，记录数：%d（涉及 %d 种物品），文件大小：%.1f KB' % (
                hstats['build_count'], hstats['first_version'], hstats['group_count'], hstats['variant_count'], hstats['distinct_items'], history_kb),
            '  说明：相邻有数据版本（同大版本十分位差<=1，或跨大版本9->0交界）才连成区间，否则只记单独版本；组内共享 priceType。',
        ]
        if hstats.get('missing_pt_records'):
            lines.append('  [警告] 有 %d 条记录缺少 priceType，被归入 "unknown" 组！' % hstats['missing_pt_records'])

    report_text = '\n'.join(lines) + '\n'
    with open(os.path.join(OUTPUT_DIR, '处理报告.txt'), 'w', encoding='utf-8') as f:
        f.write(report_text)
    print(report_text)
    print('商城数据处理完成！')


if __name__ == '__main__':
    run_shop_processor()
