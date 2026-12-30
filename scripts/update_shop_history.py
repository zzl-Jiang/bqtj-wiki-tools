"""
当前商城数据增量入库脚本（随 mixed.py 自动运行，也可单独手动运行）

用途：
  读取仓库 xml/ 中当前版本的商城 XML，提取为精简快照增量写入 history/shop/
  （与外部全量提取工具完全相同的快照格式与内容哈希去重规则），更新 history/shop/index.json，
  并自动重新生成 wiki 用的 ShopData.json 与 ShopHistory.json。

版本号来源：
  默认读取 config/constant.py 中的 GAME_VERSION（手动维护），无需在命令行输入版本号。

与 mixed.py 的集成及安全设计：
  - mixed.py 通过 POST_SCRIPTS 列表在全部 parse_* 脚本跑完后、最终 data 快照对比前自动调用本脚本。
  - 全库内容查重幂等：当前 xml/ 商城快照若与 history 中任意已收录构建完全一致，直接跳过、不改动文件，
    因此每天重复运行 mixed.py 不会重复新增历史版本。
  - 版本号防呆：xml/ 有新商城数据，但 GAME_VERSION 对应的构建号已在历史库且内容不同（疑似忘改版本号）时，
    默认拒绝覆盖旧版本快照，打印醒目提示并以退出码 0 跳过（不中断 mixed.py 其它数据处理）。
    若确认要修正该已收录版本本身的数据，手动加 --overwrite；若属同版本热修想保留旧快照，加 --new-entry。

用法：
  python scripts/update_shop_history.py                    # 读 config/constant.py 的 GAME_VERSION 执行
  python scripts/update_shop_history.py --dry-run          # 预演，不写文件
  python scripts/update_shop_history.py --overwrite        # 明确覆盖同版本旧快照
  python scripts/update_shop_history.py --new-entry        # 同版本热修新增一条独立构建记录
"""
import os
import re
import json
import hashlib
import argparse
import xml.etree.ElementTree as ET

from core import ValueConverter
from config import is_skipped_xml, constant
from config.shop_map import SHOP_SOURCES

XML_DIR = './xml'
HISTORY_DIR = './history/shop'
SNAPSHOT_NAME_RE = re.compile(r'^[A-Za-z]+_[0-9a-f]{16}\.json$')


# ------------------------- 与 history/shop 完全一致的提取与哈希规则 -------------------------

def _prepare_xml(raw_text):
    s = re.sub(r'<!--.*?-->', '', raw_text, flags=re.DOTALL)

    def wrap_cd(match):
        inner = match.group(1)
        if '<goods' in inner:
            return '<cdataWrap>' + inner + '</cdataWrap>'
        return ''

    s = re.sub(r'<!\[CDATA\[(.*?)\]\]>', wrap_cd, s, flags=re.DOTALL)
    s = re.sub(r'<\?xmlversion', '<?xml version', s)

    glue_re = re.compile(r'(\w+\s*=\s*"[^"]*")([a-zA-Z])')
    while True:
        s2 = glue_re.sub(r'\1 \2', s)
        if s2 == s:
            break
        s = s2
    return s


def extract_goods_records(raw_bytes):
    """与外部全量回填工具完全一致的提取逻辑（含 _father*、_fromCData 上下文与 ValueConverter 值转换）。"""
    text = raw_bytes.decode('utf-8', errors='strict')
    root = ET.fromstring(_prepare_xml(text))
    records = []

    def walk(elem, father_ctx, type_name, in_cdata, father_seen):
        tag = elem.tag
        if tag == 'cdataWrap':
            in_cdata = True
        elif tag == 'father':
            father_ctx = {
                'idx': father_seen[0],
                'name': elem.get('name'),
                'cnName': elem.get('cnName'),
                'priceType': elem.get('priceType') or elem.get('showPriceType'),
            }
            father_seen[0] += 1
            type_name = None
        elif tag == 'type':
            type_name = elem.get('name')

        if tag == 'goods':
            rec = {}
            for k, v in elem.attrib.items():
                rec[k] = ValueConverter.to_smart_value(v, k)
            for child in elem:
                if child.text and child.text.strip():
                    rec[child.tag] = ValueConverter.to_smart_value(child.text.strip(), child.tag)

            if father_ctx is not None:
                rec['_fatherIndex'] = father_ctx['idx']
                if father_ctx['name'] is not None:
                    rec['_fatherName'] = father_ctx['name']
                if father_ctx['cnName'] is not None:
                    rec['_fatherCnName'] = father_ctx['cnName']
                if father_ctx['priceType'] is not None:
                    rec['_fatherPriceType'] = father_ctx['priceType']
            if type_name is not None:
                rec['_typeName'] = type_name
            if in_cdata:
                rec['_fromCData'] = True
            records.append(rec)

        for child in elem:
            walk(child, father_ctx, type_name, in_cdata, father_seen)

    walk(root, None, None, False, [0])
    return records


def content_hash(payload):
    s = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.md5(s.encode('utf-8')).hexdigest()[:16]


def version_to_base_build(version):
    """官方版本号转基准构建号：'37.6'->3760、'37.61'->3761、'37.02'->2702、'27.6'->2760。"""
    v = str(version).strip()
    m = re.match(r'^(\d+)\.(\d+)$', v)
    if not m:
        raise ValueError('版本号格式不正确（应形如 37.6 或 37.61）：%r' % version)
    major = int(m.group(1))
    dec = m.group(2)
    minor = int(dec[0])
    patch = int(dec[1]) if len(dec) > 1 else 0
    return major * 100 + minor * 10 + patch


def collect_current_snapshots(xml_dir):
    """读取 xml/ 中全部 SHOP_SOURCES 来源，返回 (sources_map, snapshot_files, failures, stats)。"""
    sources_map = {}
    snapshot_files = {}
    failures = []
    warnings = []

    if not os.path.isdir(xml_dir):
        raise FileNotFoundError('未找到 xml/ 目录：%s' % xml_dir)

    all_bin_files = sorted(f for f in os.listdir(xml_dir)
                           if f.endswith('.bin') and not is_skipped_xml(f))

    for src_key, info in SHOP_SOURCES.items():
        suffix = info['suffix']
        matches = [f for f in all_bin_files if f.endswith(suffix)]
        if not matches:
            warnings.append('当前 xml/ 未找到来源 %s（后缀 %s），该来源本次不写入' % (src_key, suffix))
            continue
        if len(matches) > 1:
            warnings.append('来源 %s 匹配到多个文件 %s，仅使用 %s' % (src_key, matches, matches[0]))
        fn = matches[0]
        try:
            with open(os.path.join(xml_dir, fn), 'rb') as f:
                records = extract_goods_records(f.read())
        except Exception as e:
            failures.append({'source': src_key, 'file': fn, 'reason': str(e)})
            continue
        if not records:
            warnings.append('来源 %s 商品数为 0（已跳过该来源）' % src_key)
            continue

        payload = {'src': src_key, 'itemCount': len(records), 'items': records}
        fname = '%s_%s.json' % (src_key, content_hash(payload))
        snapshot_files[fname] = payload
        sources_map[src_key] = fname

    return sources_map, snapshot_files, failures, warnings


# ------------------------- 增量更新逻辑 -------------------------

def update_shop_history(version=None, build=None, new_entry=False, overwrite=False, dry_run=False,
                        xml_dir=XML_DIR, history_dir=HISTORY_DIR, refresh_wiki=True):
    index_path = os.path.join(history_dir, 'index.json')
    if not os.path.isfile(index_path):
        raise FileNotFoundError('缺少历史索引：%s' % index_path)

    with open(index_path, 'r', encoding='utf-8') as f:
        index = json.load(f)

    index.setdefault('builds', {})
    index.setdefault('buildOrder', [])
    existing_builds = index['builds']

    sources_map, new_snapshots, failures, warnings = collect_current_snapshots(xml_dir)

    print('当前 xml/ 解析出商城来源 %d 个。' % len(sources_map))
    for w in warnings:
        print('  [提示]', w)

    if failures:
        print('错误：有来源解析失败，未写入任何文件：')
        for f in failures:
            print('  [失败]', f)
        raise SystemExit(1)

    if not sources_map:
        print('警告：当前 xml/ 未解析出任何商城商品，跳过历史入库。')
        if refresh_wiki and not dry_run:
            _refresh_wiki_outputs()
        return {'changed': False, 'skipped': 'empty'}

    ver = version if version is not None else constant.GAME_VERSION
    ver_str = str(ver).strip() if ver is not None and str(ver).strip() else ''
    cur_build_order = sorted(int(b) for b in existing_builds.keys())

    def _refresh_and_return(result):
        if refresh_wiki and not dry_run:
            _refresh_wiki_outputs()
        return result

    # 1. 全库内容查重：当前 xml/ 快照与任意已收录构建完全一致 -> 幂等跳过（重复跑 mixed.py 零副作用）
    identical_builds = sorted(int(b) for b, e in existing_builds.items() if e.get('sources') == sources_map)
    if identical_builds and not new_entry and not overwrite and build is None:
        b0 = max(identical_builds)
        vname = existing_builds[str(b0)].get('versionNumber')
        print('当前 xml/ 商城快照与已收录构建 %d（版本 %s）完全一致，历史库无需更新。' % (b0, vname))
        return _refresh_and_return({'changed': False, 'build': b0, 'version': vname})

    # 2. 新数据：确定目标版本与构建号（带防呆保护）
    target_build = None
    target_version = None
    action = ''

    if build is not None:
        target_build = int(build)
        target_version = ver_str or existing_builds.get(str(target_build), {}).get('versionNumber')
        action = '按指定构建号写入/更新'
        if str(target_build) in existing_builds and not overwrite and not new_entry:
            print('⚠ [历史跳过] 指定构建号 %d 已存在。若确认覆盖请加 --overwrite，若要保留旧快照请改用其他构建号。' % target_build)
            return _refresh_and_return({'changed': False, 'skipped': 'build_exists', 'build': target_build})
    elif ver_str:
        base_build = version_to_base_build(ver_str)
        target_version = ver_str
        if new_entry:
            same_ver = [int(b) for b, info in existing_builds.items() if info.get('versionNumber') == target_version]
            cand = base_build
            if same_ver and max(same_ver) >= cand:
                cand = max(same_ver) + 1
            while str(cand) in existing_builds:
                cand += 1
            target_build = cand
            action = '同版本热修新增独立构建条目'
        elif str(base_build) in existing_builds:
            exist_ver = existing_builds[str(base_build)].get('versionNumber')
            if exist_ver == target_version and not overwrite:
                print('⚠ [历史跳过] config/constant.py 的 GAME_VERSION=%r 对应的构建 %d 已在历史库中，但当前 xml/ 数据与归档不同！' % (target_version, base_build))
                print('   -> 若是游戏已更新版本：请先把 config/constant.py 的 GAME_VERSION 改为新版本号（如 "37.6"）再运行 mixed.py。')
                print('   -> 若是修正该已收录版本本身：手动执行 python scripts/update_shop_history.py --overwrite；')
                print('      若想保留旧快照新增一条热修记录：加 --new-entry。')
                print('   本次未修改 history/shop/，继续正常刷新 wiki 产物。')
                return _refresh_and_return({'changed': False, 'skipped': 'version_conflict', 'build': base_build, 'version': target_version})
            if exist_ver != target_version:
                cand = base_build
                while str(cand) in existing_builds:
                    cand += 1
                target_build = cand
                action = '基准构建号被其他版本占用，顺延分配新构建号'
            else:
                target_build = base_build
                action = '覆盖更新已有同版本快照（--overwrite）'
        else:
            target_build = base_build
            action = '新增版本构建'
            if cur_build_order and target_build < cur_build_order[-1]:
                print('  [注意] 目标构建号 %d 早于当前最大构建号 %d，将按整数顺序插入 buildOrder。' % (target_build, cur_build_order[-1]))
    else:
        print('⚠ [历史跳过] 当前 xml/ 有新商城数据，但 config/constant.py 的 GAME_VERSION 为空，未写入历史库。')
        print('   请填写 GAME_VERSION（如 "37.6"）后重新运行。本次继续正常刷新 wiki 产物。')
        return _refresh_and_return({'changed': False, 'skipped': 'missing_version'})

    # 组装新的 index 内存副本
    new_index = json.loads(json.dumps(index, ensure_ascii=False))

    prev_entry = new_index['builds'].get(str(target_build), {})
    new_entry_data = dict(prev_entry)
    new_entry_data['sources'] = sources_map
    if target_version:
        new_entry_data['versionNumber'] = target_version

    new_index['builds'][str(target_build)] = new_entry_data
    new_build_order = sorted(set(int(b) for b in new_index['buildOrder']) | {int(k) for k in new_index['builds'].keys()})
    new_index['buildOrder'] = new_build_order
    if 'missingBuilds' in new_index:
        new_index['missingBuilds'] = [b for b in new_index['missingBuilds'] if b not in new_build_order]

    # 统计将被清理的无引用旧快照
    referenced_files = set()
    for e in new_index['builds'].values():
        referenced_files.update(e.get('sources', {}).values())

    snap_dir = os.path.join(history_dir, 'snapshots')
    orphans = []
    if os.path.isdir(snap_dir):
        orphans = [f for f in os.listdir(snap_dir)
                   if f not in referenced_files and SNAPSHOT_NAME_RE.match(f)
                   and os.path.isfile(os.path.join(snap_dir, f))]

    print('目标操作：%s -> 构建号 %d（版本号 %s）' % (action, target_build, target_version or '(沿用原有/未设置)'))
    print('buildOrder 变化：%d -> %d（插入位置：%s）' % (
        len(cur_build_order), len(new_build_order),
        new_build_order.index(target_build) if target_build in new_build_order else '-'))

    if dry_run:
        print('[DRY RUN] 仅预演，未修改任何文件。')
        return {'changed': True, 'build': target_build, 'version': target_version, 'dry_run': True}

    os.makedirs(snap_dir, exist_ok=True)
    written = 0
    for fname, payload in new_snapshots.items():
        path = os.path.join(snap_dir, fname)
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2)
        if os.path.isfile(path):
            with open(path, 'r', encoding='utf-8') as f:
                if f.read() == text:
                    continue
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        written += 1

    for fname in orphans:
        os.remove(os.path.join(snap_dir, fname))

    with open(index_path, 'w', encoding='utf-8') as f:
        f.write(json.dumps(new_index, ensure_ascii=False, sort_keys=True, indent=2))

    print('写入完成：新增/更新快照文件 %d 个，清理无引用旧快照 %d 个，index.json 已更新。' % (written, len(orphans)))

    if refresh_wiki:
        _refresh_wiki_outputs()
    return {'changed': True, 'build': target_build, 'version': target_version}


def _refresh_wiki_outputs():
    """更新完历史归档后，顺带重新生成当前与历史 wiki JSON（脚本可被单独运行或在脚本内调用）。"""
    import importlib.util
    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'parse_shop.py')
    spec = importlib.util.spec_from_file_location('parse_shop', script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError('无法加载 parse_shop.py 模块定义: %s' % script_path)
    ps = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ps)
    ps.run_shop_processor()


def main():
    parser = argparse.ArgumentParser(description='将当前 xml/ 商城数据按 config/constant.py 的版本号增量更新到 history/shop/')
    parser.add_argument('--version', default=None, help='临时覆盖版本号（默认读取 config/constant.py 的 GAME_VERSION）')
    parser.add_argument('--build', type=int, default=None, help='直接指定构建号整数键（如 3760），优先级高于版本号推导')
    parser.add_argument('--overwrite', action='store_true', help='允许覆盖历史库中已存在但内容不同的同版本构建快照')
    parser.add_argument('--new-entry', action='store_true', help='同版本号热修时新增一条独立构建记录（顺延构建号）')
    parser.add_argument('--dry-run', action='store_true', help='只预演，不写任何文件')
    parser.add_argument('--xml-dir', default=XML_DIR, help='当前 XML 目录（默认 ./xml）')
    parser.add_argument('--history-dir', default=HISTORY_DIR, help='历史归档目录（默认 ./history/shop）')
    parser.add_argument('--no-refresh', action='store_true', help='只更新 history，不顺便重跑 parse_shop.py 生成 wiki JSON')
    args = parser.parse_args()

    update_shop_history(
        version=args.version, build=args.build, new_entry=args.new_entry, overwrite=args.overwrite, dry_run=args.dry_run,
        xml_dir=args.xml_dir, history_dir=args.history_dir, refresh_wiki=(not args.no_refresh and not args.dry_run),
    )


if __name__ == '__main__':
    main()
