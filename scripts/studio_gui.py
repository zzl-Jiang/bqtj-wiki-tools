"""
爆枪突击 Wiki 数据工作台（Tkinter 可视化界面）

特性：
- 仅依赖 Python 标准库（tkinter / subprocess / threading / queue），不新增第三方依赖。
- 业务逻辑仍唯一由 scripts/parse_*.py 与 update_shop_history.py 提供，本脚本不重复实现任何解析规则。
- 运行方式：直接子进程调用现有脚本（sys.executable），cwd 固定为仓库根目录，实时读取 UTF-8 日志输出。
  进程隔离保证单个解析脚本异常不会拖垮 GUI，且无需处理 PyInstaller 冻结后的 sys.executable 问题。
- 不命名为 parse_*.py，也不声明 OUTPUT_DIR 常量，避免被 mixed.py 自动发现或正则误分组。

启动：
  python scripts/studio_gui.py
  或双击仓库根目录的「启动工作台.bat」。
"""
import datetime
import glob
import importlib.util
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, scrolledtext, ttk

# ------------------------- 路径与常量 -------------------------

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, 'scripts')
CONSTANT_FILE = os.path.join(REPO_ROOT, 'config', 'constant.py')
DATA_DIR = os.path.join(REPO_ROOT, 'data')
XML_DIR = os.path.join(REPO_ROOT, 'xml')

PRIORITY_SCRIPTS = ['parse_arms', 'parse_suit']
# parse_things 的武器/套装碎片补丁依赖前置数据（与 mixed.py 注释一致）
DEPENDENCIES = {'parse_things': ['parse_arms', 'parse_suit']}

OUTPUT_DIR_RE = re.compile(r"OUTPUT_DIR\s*=\s*['\"]\./data/([^'\"]+)['\"]")
WIKI_PREFIX_RE = re.compile(r"OutputWriter\.write\(\s*[^,]+,\s*[^,]+,\s*['\"]([^'\"]+)['\"]")
EXTRA_PAGE_RE = re.compile(r"(?:\b0\s*:\s*|['\"]PageName['\"]\s*:\s*)['\"](Data:[A-Za-z0-9_]+\.json)['\"]")
TS_RE = re.compile(r'_\d{8}_\d{6}')
GAME_VERSION_RE = re.compile(r"^(GAME_VERSION\s*=\s*)['\"][^'\"]*['\"]", re.MULTILINE)
VERSION_FMT_RE = re.compile(r'^\d+\.\d+$')


def load_mixed_module():
    """按路径加载 scripts/mixed.py，复用其 snapshot / build_script_map 等纯函数（不触发 main）。"""
    path = os.path.join(SCRIPTS_DIR, 'mixed.py')
    spec = importlib.util.spec_from_file_location('mixed_for_studio', path)
    if spec is None or spec.loader is None:
        raise RuntimeError('无法加载 scripts/mixed.py 模块定义')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ------------------------- 非界面辅助函数（可独立测试） -------------------------

def read_game_version():
    with open(CONSTANT_FILE, 'r', encoding='utf-8') as f:
        content = f.read()
    m = re.search(r"GAME_VERSION\s*=\s*['\"]([^'\"]*)['\"]", content)
    return m.group(1) if m else ''


def write_game_version(version):
    """定点替换 constant.py 中 GAME_VERSION 那一行，保留其余注释与格式。"""
    version = version.strip()
    if not VERSION_FMT_RE.match(version):
        raise ValueError('版本号格式不正确，应为类似 37.5、37.01 的数字.数字形式')
    with open(CONSTANT_FILE, 'r', encoding='utf-8') as f:
        content = f.read()
    new_content, count = GAME_VERSION_RE.subn(
        lambda m: "%s'%s'" % (m.group(1), version), content, count=1
    )
    if count != 1:
        raise RuntimeError('未能在 config/constant.py 中定位到 GAME_VERSION 定义')
    if new_content != content:
        with open(CONSTANT_FILE, 'w', encoding='utf-8') as f:
            f.write(new_content)
    return version


def get_git_info():
    """返回 (分支名, 工作区状态摘要文字, 是否有未提交变更)。失败时返回提示。"""
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
    try:
        branch = subprocess.run(
            ['git', 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=REPO_ROOT,
            capture_output=True, text=True, encoding='utf-8', timeout=5, creationflags=flags
        ).stdout.strip() or '(未知)'
        status_out = subprocess.run(
            ['git', 'status', '--porcelain'], cwd=REPO_ROOT,
            capture_output=True, text=True, encoding='utf-8', timeout=8, creationflags=flags
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        return '(读取失败)', 'git 不可用: %s' % exc, False

    lines = [ln for ln in status_out.splitlines() if ln.strip()]
    tracked_dirs = set()
    other_count = 0
    for ln in lines:
        path = ln[3:].strip().strip('"')
        top = path.split('/')[0] + '/' if '/' in path else path
        if top in ('xml/', 'history/', 'config/', 'scripts/'):
            tracked_dirs.add(top.rstrip('/'))
        else:
            other_count += 1
    parts = []
    if tracked_dirs:
        parts.append('共享/代码目录改动: ' + ', '.join(sorted(tracked_dirs)))
    if other_count:
        parts.append('其他文件 %d 项' % other_count)
    summary = '；'.join(parts) if parts else '工作区干净'
    return branch, summary, bool(lines)


def scan_xml_info():
    """返回 (bin 文件数, 最新修改时间戳 float, 格式化字符串)。"""
    paths = [p for p in glob.glob(os.path.join(XML_DIR, '**', '*.bin'), recursive=True) if os.path.isfile(p)]
    mtimes = []
    for p in paths:
        try:
            mtimes.append(os.path.getmtime(p))
        except OSError:
            pass
    latest = max(mtimes) if mtimes else 0.0
    text = datetime.datetime.fromtimestamp(latest).strftime('%Y-%m-%d %H:%M:%S') if latest else '无'
    return len(paths), latest, text


def discover_scripts():
    """扫描 scripts/parse_*.py，返回 [{name, output_dir, wiki_prefix, extra_pages}]（output_dir 为 data 下相对目录）。"""
    items = []
    for path in sorted(glob.glob(os.path.join(SCRIPTS_DIR, 'parse_*.py'))):
        name = os.path.splitext(os.path.basename(path))[0]
        with open(path, 'r', encoding='utf-8') as f:
            content = f.read()
        m = OUTPUT_DIR_RE.search(content)
        out_rel = m.group(1).replace('\\', '/') if m else ''
        wp = WIKI_PREFIX_RE.search(content)
        extra_pages = list(dict.fromkeys(EXTRA_PAGE_RE.findall(content)))
        items.append({
            'name': name,
            'output_dir': out_rel,
            'wiki_prefix': wp.group(1) if wp else None,
            'extra_pages': extra_pages,
        })
    return items


def dataset_status(output_rel, xml_latest):
    """返回 (状态文字, 状态类别, 最新生成时间文字)。类别: ok / warn / none。"""
    abs_dir = os.path.join(DATA_DIR, output_rel) if output_rel else ''
    candidates = []
    if abs_dir and os.path.isdir(abs_dir):
        for entry in os.scandir(abs_dir):
            if entry.is_file() and not entry.name.endswith('.txt'):
                candidates.append(entry.path)
        if not candidates:
            json_sub = os.path.join(abs_dir, 'json')
            if os.path.isdir(json_sub):
                candidates = [e.path for e in os.scandir(json_sub) if e.is_file() and e.name.endswith('.json')]
    if not candidates:
        return '✗ 尚未生成', 'none', '-'

    latest = max(os.path.getmtime(p) for p in candidates)
    dt_text = datetime.datetime.fromtimestamp(latest).strftime('%Y-%m-%d %H:%M')
    if xml_latest and xml_latest > latest + 2:
        return '⚠ XML 有更新', 'warn', dt_text
    return '✓ 基于当前 XML', 'ok', dt_text


def compute_diff_rows(before, after, script_map, script_info_map):
    """与 mixed.report_diff 同一判定规则，返回底部对照表行。

    展示规则：
    - 数据集的 json/ 子目录下「独立 JSON」合并为每数据集一行，标明变动数与 Excel 批量上传对应关系；
    - 其它单条 JSON（ShopData_<TS>.json、unendEnemy.json、head.json 等）逐条列出并精确给出 Data 页面。
    """
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    changed = sorted(k for k in set(before) & set(after) if before[k] != after[k])

    dir_groups = {}  # dataset -> {'新增': n, '修改': n, '移除': n}
    rows = []
    for kind, keys in (('新增', added), ('修改', changed), ('移除', removed)):
        for key in keys:
            parts = key.split('/')[:-1]
            dataset = '/'.join(parts)
            for i in range(len(parts), 0, -1):
                cand = '/'.join(parts[:i])
                if cand in script_map:
                    dataset = cand
                    break
            script_name = script_map.get(dataset, '')
            meta = script_info_map.get(script_name, {})

            # 判断是否为标准处理器的 json/ 独立文件（如 arms/json/xxx.json）
            rel_after_dataset = key[len(dataset):].lstrip('/') if dataset and key.startswith(dataset) else key
            if meta.get('wiki_prefix') and rel_after_dataset.startswith('json/'):
                g = dir_groups.setdefault(dataset, {'新增': 0, '修改': 0, '移除': 0})
                g[kind] += 1
                continue

            base = key.rsplit('/', 1)[-1][:-len('.json')] if key.endswith('.json') else key
            if base.endswith('_<TS>'):
                base = base[:-len('_<TS>')]
            if meta.get('wiki_prefix') and base.endswith('数据汇总'):
                wiki = '本地汇总留档（条目上传走同批 Excel；批量页面见上方目录行）'
            else:
                # 单条 JSON 与 Wiki 页同名约定：如 ShopData.json、unendEnemy.json、head.json
                wiki = 'Data:%s.json' % base
            rows.append({
                'kind': kind,
                'dataset': dataset or '(根目录)',
                'file': key,
                'wiki': wiki,
                'open_path': find_real_file(key),
            })

    group_rows = []
    for dataset in sorted(dir_groups):
        g = dir_groups[dataset]
        script_name = script_map.get(dataset, '')
        meta = script_info_map.get(script_name, {})
        prefix = meta.get('wiki_prefix')
        total = g['新增'] + g['修改'] + g['移除']
        counts_text = ' / '.join('%s %d' % (k, v) for k, v in g.items() if v)
        wiki = 'Excel 批量上传（与独立 JSON 对应）：Data:%s/<条目名>.json' % prefix
        if meta.get('extra_pages'):
            wiki += '；另含模块页：' + ', '.join(meta['extra_pages'])
        group_rows.append({
            'kind': '目录汇总',
            'dataset': dataset,
            'file': 'data/%s/json/（共变动 %d 个独立 JSON：%s）' % (dataset, total, counts_text),
            'wiki': wiki,
            'open_path': os.path.join(DATA_DIR, dataset, 'json'),
        })
    return group_rows + rows


def find_real_file(rel_key):
    """把带 <TS> 占位或普通相对路径映射到 data/ 下最新的一份真实文件（用于打开目录并选中）。"""
    rel_dir, fname_pattern = os.path.split(rel_key)
    base_dir = os.path.join(DATA_DIR, rel_dir)
    if '<TS>' in fname_pattern:
        prefix, suffix = fname_pattern.split('<TS>', 1)
        candidates = [p for p in glob.glob(os.path.join(base_dir, '*')) if os.path.isfile(p)
                      and os.path.basename(p).startswith(prefix) and os.path.basename(p).endswith(suffix)]
    else:
        p = os.path.join(base_dir, fname_pattern)
        candidates = [p] if os.path.isfile(p) else []
    if not candidates:
        return base_dir if os.path.isdir(base_dir) else DATA_DIR
    return max(candidates, key=lambda p: os.path.getmtime(p))


def open_in_explorer(path, select=False):
    """在资源管理器中打开目录（select=True 时尝试选中具体文件）。"""
    try:
        if os.name == 'nt':
            if select and os.path.isfile(path):
                subprocess.Popen(['explorer', '/select,', os.path.normpath(path)])
            else:
                os.startfile(path)  # noqa: S606 - 本机工具打开本地目录
        else:
            subprocess.Popen(['xdg-open', path])
    except OSError as exc:
        messagebox.showwarning('打开目录失败', str(exc))


# ------------------------- 主界面 -------------------------

class StudioApp:
    def __init__(self, root):
        self.root = root
        self.root.title('爆枪突击 Wiki 数据工作台')
        self.root.geometry('1320x860')
        self.root.minsize(1120, 740)

        self.msg_queue = queue.Queue()
        self.worker_running = False
        self.current_proc = None
        self.scripts = discover_scripts()
        self.checked = {s['name']: True for s in self.scripts}
        self.row_script = {}  # tree iid -> script name
        self.script_info_map = {s['name']: s for s in self.scripts}
        self.xml_latest = 0.0

        self.mixed_mod = load_mixed_module()
        self.script_map = self.mixed_mod.build_script_map(SCRIPTS_DIR)

        self._setup_style()
        self._build_ui()
        self._refresh_overview()
        self.root.protocol('WM_DELETE_WINDOW', self._on_close)
        self.root.after(100, self._poll_queue)

    def _setup_style(self):
        for name in ('TkDefaultFont', 'TkTextFont', 'TkHeadingFont', 'TkMenuFont', 'TkCaptionFont'):
            try:
                tkfont.nametofont(name).configure(family='Microsoft YaHei UI', size=10)
            except tk.TclError:
                pass
        style = ttk.Style()
        if 'clam' in style.theme_names():
            style.theme_use('clam')
        style.configure('Treeview', rowheight=26)
        style.configure('Treeview.Heading', font=('Microsoft YaHei UI', 10, 'bold'))
        style.configure('Accent.TButton', font=('Microsoft YaHei UI', 10, 'bold'))

    def _build_ui(self):
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill=tk.BOTH, expand=True)
        outer.rowconfigure(1, weight=3)
        outer.rowconfigure(2, weight=1)
        outer.columnconfigure(0, weight=1)

        # ---- 顶部：仓库与版本状态栏 ----
        top = ttk.LabelFrame(outer, text='仓库与版本状态', padding=8)
        top.grid(row=0, column=0, sticky='ew', pady=(0, 8))
        top.columnconfigure(1, weight=1)

        self.lbl_repo = ttk.Label(top, text='仓库: %s' % REPO_ROOT)
        self.lbl_repo.grid(row=0, column=0, columnspan=4, sticky='w')

        self.lbl_git = ttk.Label(top, text='分支: 读取中...')
        self.lbl_git.grid(row=1, column=0, columnspan=4, sticky='w', pady=(2, 6))

        ttk.Label(top, text='GAME_VERSION:').grid(row=2, column=0, sticky='w')
        self.var_version = tk.StringVar()
        self.ent_version = ttk.Entry(top, textvariable=self.var_version, width=12)
        self.ent_version.grid(row=2, column=1, sticky='w', padx=(4, 6))
        self.btn_save_ver = ttk.Button(top, text='保存版本号到配置', command=self._on_save_version)
        self.btn_save_ver.grid(row=2, column=2, sticky='w', padx=(0, 12))

        self.lbl_xml = ttk.Label(top, text='xml/: 统计中...')
        self.lbl_xml.grid(row=2, column=3, columnspan=2, sticky='w')

        self.btn_refresh = ttk.Button(top, text='刷新状态', command=self._refresh_overview)
        self.btn_refresh.grid(row=2, column=5, sticky='e')
        top.columnconfigure(4, weight=1)

        # ---- 中部左右分栏 ----
        mid = ttk.Panedwindow(outer, orient=tk.HORIZONTAL)
        mid.grid(row=1, column=0, sticky='nsew', pady=(0, 8))

        # 左侧：任务勾选与数据总览
        left = ttk.LabelFrame(mid, text='任务选择与数据总览（单击行勾选/取消，双击打开目录）', padding=6)
        mid.add(left, weight=3)
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)

        lbar = ttk.Frame(left)
        lbar.grid(row=0, column=0, sticky='ew', pady=(0, 6))
        self.btn_sel_all = ttk.Button(lbar, text='全选（全量流程）', command=lambda: self._set_all_checked(True))
        self.btn_sel_all.pack(side=tk.LEFT)
        self.btn_sel_none = ttk.Button(lbar, text='全不选', command=lambda: self._set_all_checked(False))
        self.btn_sel_none.pack(side=tk.LEFT, padx=(6, 12))
        ttk.Label(
            lbar, text='勾选 parse_shop 时自动先更新商城历史（在 shop 前执行）', foreground='#555555'
        ).pack(side=tk.LEFT)

        cols = ('check', 'name', 'out', 'status', 'time')
        self.tree_tasks = ttk.Treeview(left, columns=cols, show='headings', selectmode='browse')
        headings = [('check', '选择', 52), ('name', '处理器', 165), ('out', '数据目录', 130),
                    ('status', '数据时效状态', 135), ('time', '最新产物时间', 130)]
        for cid, text, width in headings:
            self.tree_tasks.heading(cid, text=text)
            self.tree_tasks.column(cid, width=width, anchor='center' if cid in ('check', 'status') else 'w',
                                   stretch=(cid in ('name', 'out')))
        self.tree_tasks.tag_configure('ok', foreground='#1a7f37')
        self.tree_tasks.tag_configure('warn', foreground='#b45309')
        self.tree_tasks.tag_configure('none', foreground='#6b7280')
        self.tree_tasks.grid(row=1, column=0, sticky='nsew')

        vsb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.tree_tasks.yview)
        self.tree_tasks.configure(yscrollcommand=vsb.set)
        vsb.grid(row=1, column=1, sticky='ns')

        self.tree_tasks.bind('<Button-1>', self._on_task_click)
        self.tree_tasks.bind('<space>', self._on_task_space)
        self.tree_tasks.bind('<Double-1>', self._on_task_open_dir)

        bbar = ttk.Frame(left)
        bbar.grid(row=2, column=0, columnspan=2, sticky='ew', pady=(8, 0))
        self.btn_run = ttk.Button(bbar, text='▶ 运行选中处理器', style='Accent.TButton', command=self._on_run_tasks)
        self.btn_run.pack(side=tk.LEFT)
        self.btn_open_data = ttk.Button(bbar, text='打开选中项目录', command=self._open_selected_task_dir)
        self.btn_open_data.pack(side=tk.LEFT, padx=(8, 0))
        self.lbl_progress = ttk.Label(bbar, text='就绪', foreground='#1a7f37')
        self.lbl_progress.pack(side=tk.RIGHT)

        # 右侧：实时日志（商城历史入库已并入主流程，在 parse_shop 前自动执行）
        right = ttk.LabelFrame(mid, text='实时运行日志', padding=6)
        mid.add(right, weight=2)
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)
        self.txt_log = scrolledtext.ScrolledText(right, state=tk.DISABLED, wrap=tk.WORD)
        self.txt_log.grid(row=0, column=0, sticky='nsew')
        self.btn_clear_log = ttk.Button(right, text='清空日志', command=self._clear_log)
        self.btn_clear_log.grid(row=1, column=0, sticky='e', pady=(4, 0))

        # ---- 底部：本次变动产物对照表 ----
        bottom = ttk.LabelFrame(outer, text='本次运行变动产物对照（与 mixed.py 同一对比规则，仅统计 data/ 下 JSON 内容变化）', padding=6)
        bottom.grid(row=2, column=0, sticky='nsew')
        bottom.rowconfigure(0, weight=1)
        bottom.columnconfigure(0, weight=1)

        dcols = ('kind', 'dataset', 'file', 'wiki')
        self.diff_open_map = {}
        self.tree_diff = ttk.Treeview(bottom, columns=dcols, show='headings', selectmode='browse', height=5)
        for cid, text, width in [('kind', '类型', 75), ('dataset', '所属数据集', 120),
                                 ('file', '变动对象（独立 JSON 已按目录合并）', 430), ('wiki', '对应 Wiki 上传方式与页面', 500)]:
            self.tree_diff.heading(cid, text=text)
            self.tree_diff.column(cid, width=width, anchor='center' if cid == 'kind' else 'w', stretch=(cid == 'wiki'))
        self.tree_diff.tag_configure('新增', foreground='#1a7f37')
        self.tree_diff.tag_configure('修改', foreground='#b45309')
        self.tree_diff.tag_configure('移除', foreground='#b91c1c')
        self.tree_diff.tag_configure('目录汇总', foreground='#1a56db')
        self.tree_diff.grid(row=0, column=0, sticky='nsew')
        dvsb = ttk.Scrollbar(bottom, orient=tk.VERTICAL, command=self.tree_diff.yview)
        self.tree_diff.configure(yscrollcommand=dvsb.set)
        dvsb.grid(row=0, column=1, sticky='ns')

        self.btn_open_diff = ttk.Button(bottom, text='打开选中项目录 / 文件位置', command=self._open_selected_diff_file)
        self.btn_open_diff.grid(row=1, column=0, sticky='w', pady=(4, 0))
        self.lbl_diff_summary = ttk.Label(bottom, text='尚未运行任务')
        self.lbl_diff_summary.grid(row=1, column=0, sticky='e', pady=(4, 0))

    # ------------------------- 状态刷新与辅助 -------------------------

    def _refresh_overview(self):
        self.var_version.set(read_game_version())
        branch, git_summary, dirty = get_git_info()
        self.lbl_git.config(
            text='分支: %s   |   %s' % (branch, git_summary),
            foreground='#b45309' if dirty else '#1a7f37'
        )
        count, latest, dt_text = scan_xml_info()
        self.xml_latest = latest
        self.lbl_xml.config(text='xml/ 共 %d 个 .bin，最后更新: %s' % (count, dt_text))

        self.tree_tasks.delete(*self.tree_tasks.get_children())
        self.row_script.clear()
        for s in self.scripts:
            status_text, tag, mtime_text = dataset_status(s['output_dir'], self.xml_latest)
            mark = '☑' if self.checked.get(s['name'], True) else '☐'
            iid = self.tree_tasks.insert(
                '', tk.END, values=(mark, s['name'], 'data/' + s['output_dir'], status_text, mtime_text),
                tags=(tag,)
            )
            self.row_script[iid] = s['name']
        self._append_log('[状态刷新] GAME_VERSION=%s，xml 文件 %d 个' % (self.var_version.get(), count))

    def _set_all_checked(self, value):
        if self.worker_running:
            return
        for name in self.checked:
            self.checked[name] = value
        for iid, name in self.row_script.items():
            vals = list(self.tree_tasks.item(iid, 'values'))
            vals[0] = '☑' if value else '☐'
            self.tree_tasks.item(iid, values=vals)

    def _on_task_click(self, event):
        if self.tree_tasks.identify_region(event.x, event.y) != 'cell':
            return
        iid = self.tree_tasks.identify_row(event.y)
        if iid in self.row_script:
            name = self.row_script[iid]
            self.checked[name] = not self.checked[name]
            vals = list(self.tree_tasks.item(iid, 'values'))
            vals[0] = '☑' if self.checked[name] else '☐'
            self.tree_tasks.item(iid, values=vals)

    def _on_task_space(self, _event):
        sel = self.tree_tasks.selection()
        if sel and not self.worker_running:
            iid = sel[0]
            if iid in self.row_script:
                name = self.row_script[iid]
                self.checked[name] = not self.checked[name]
                vals = list(self.tree_tasks.item(iid, 'values'))
                vals[0] = '☑' if self.checked[name] else '☐'
                self.tree_tasks.item(iid, values=vals)

    def _on_task_open_dir(self, _event):
        self._open_selected_task_dir()

    def _open_selected_task_dir(self):
        sel = self.tree_tasks.selection()
        if not sel:
            messagebox.showinfo('提示', '请先在左侧表格选中一个数据集')
            return
        name = self.row_script.get(sel[0])
        out_rel = self.script_info_map.get(name, {}).get('output_dir', '')
        path = os.path.join(DATA_DIR, out_rel) if out_rel else DATA_DIR
        if not os.path.isdir(path):
            os.makedirs(path, exist_ok=True)
        open_in_explorer(path)

    def _open_selected_diff_file(self):
        sel = self.tree_diff.selection()
        if not sel:
            messagebox.showinfo('提示', '请先在底部表格选中一条变动记录')
            return
        target = self.diff_open_map.get(sel[0])
        if not target:
            messagebox.showinfo('提示', '该变动文件已被移除或不存在')
            return
        open_in_explorer(target, select=os.path.isfile(target))

    def _append_log(self, text):
        self.txt_log.configure(state=tk.NORMAL)
        self.txt_log.insert(tk.END, text.rstrip('\n') + '\n')
        self.txt_log.see(tk.END)
        self.txt_log.configure(state=tk.DISABLED)

    def _clear_log(self):
        self.txt_log.configure(state=tk.NORMAL)
        self.txt_log.delete('1.0', tk.END)
        self.txt_log.configure(state=tk.DISABLED)

    def _set_running(self, running, progress_text=None):
        self.worker_running = running
        state = tk.DISABLED if running else tk.NORMAL
        for btn in (self.btn_run, self.btn_save_ver, self.btn_refresh,
                    self.btn_sel_all, self.btn_sel_none, self.btn_open_data):
            btn.configure(state=state)
        self.ent_version.configure(state=state)
        if progress_text is not None:
            self.lbl_progress.config(text=progress_text, foreground='#1a56db' if running else '#1a7f37')

    def _on_save_version(self):
        ver = self.var_version.get().strip()
        try:
            write_game_version(ver)
        except (ValueError, RuntimeError, OSError) as exc:
            messagebox.showerror('保存失败', str(exc))
            return
        messagebox.showinfo('已保存', '已将 config/constant.py 的 GAME_VERSION 更新为 %s' % ver)
        self._refresh_overview()

    # ------------------------- 任务执行 -------------------------

    def _ordered_selected_tasks(self):
        selected = {name for name, val in self.checked.items() if val}
        # 自动补齐 parse_things 的依赖
        added_deps = []
        changed = True
        while changed:
            changed = False
            for name in list(selected):
                for dep in DEPENDENCIES.get(name, []):
                    if dep not in selected:
                        selected.add(dep)
                        added_deps.append(dep)
                        changed = True
        priority = [n for n in PRIORITY_SCRIPTS if n in selected]
        rest = sorted(n for n in selected if n not in PRIORITY_SCRIPTS)
        return priority + rest, sorted(set(added_deps))

    def _on_run_tasks(self):
        if self.worker_running:
            return
        ordered, auto_added = self._ordered_selected_tasks()
        if not ordered:
            messagebox.showinfo('提示', '请至少勾选一个要运行的处理器')
            return
        if auto_added:
            messagebox.showinfo(
                '已自动补齐依赖',
                'parse_things 的碎片补丁依赖前置数据，已自动为你加入：%s' % ', '.join(auto_added)
            )

        steps = []
        if 'parse_shop' in ordered:
            # 与 mixed.py 一致：在 parse_shop 前先增量更新 history/shop（--no-refresh），
            # 随后由 parse_shop 统一生成一次带时间戳的商城 wiki JSON
            ver = self.var_version.get().strip()
            if not VERSION_FMT_RE.match(ver):
                messagebox.showerror('版本号格式有误', '运行包含 parse_shop 的任务前，请先在上方填写合法版本号（如 37.5）。')
                return
            current_cfg = read_game_version()
            if ver != current_cfg:
                ok = messagebox.askyesno(
                    '同步 GAME_VERSION',
                    '上方输入的版本号 %s 与 config/constant.py 当前值 %s 不一致。\n\n'
                    '是否先将其写入 config/constant.py 再执行商城历史更新？' % (ver, current_cfg)
                )
                if ok:
                    try:
                        write_game_version(ver)
                        self._append_log('[版本号] 已写回 config/constant.py: %s -> %s' % (current_cfg, ver))
                    except (ValueError, RuntimeError, OSError) as exc:
                        messagebox.showerror('保存失败', str(exc))
                        return
            maint_cmd = [
                sys.executable, os.path.join('scripts', 'update_shop_history.py'),
                '--no-refresh', '--version', ver
            ]
            steps.append(('前置更新商城历史 update_shop_history', maint_cmd))

        for name in ordered:
            steps.append((name, [sys.executable, os.path.join('scripts', name + '.py')]))
        self._launch_worker(steps)

    def _launch_worker(self, steps):
        self._set_running(True, '准备执行 %d 个步骤...' % len(steps))
        threading.Thread(target=self._worker_main, args=(steps,), daemon=True).start()

    def _run_subprocess_streaming(self, cmd, label):
        env = os.environ.copy()
        env['PYTHONIOENCODING'] = 'utf-8'
        env['PYTHONUNBUFFERED'] = '1'
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
        header = ('\n' + '=' * 64 + '\n开始: %s\n命令: %s\n' + '=' * 64) % (label, ' '.join(cmd))
        self.msg_queue.put(('log', header))

        proc = subprocess.Popen(
            cmd, cwd=REPO_ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding='utf-8', errors='replace', bufsize=1, creationflags=flags
        )
        self.current_proc = proc
        captured = []
        stdout = proc.stdout
        if stdout is None:
            proc.kill()
            raise RuntimeError('子进程 stdout 管道未成功创建')
        try:
            for line in stdout:
                captured.append(line)
                self.msg_queue.put(('log', line))
            rc = proc.wait()
        finally:
            self.current_proc = None
        return rc, ''.join(captured)

    def _worker_main(self, steps):
        # 只快照本次涉及脚本对应的输出目录（未勾选的数据集不会被这些脚本改写）
        task_names = set()
        for _label, cmd in steps:
            for arg in cmd:
                base = os.path.basename(arg)
                if base.startswith('parse_') and base.endswith('.py'):
                    task_names.add(base[:-3])
        out_dirs = sorted({
            self.script_info_map[n]['output_dir']
            for n in task_names
            if n in self.script_info_map and self.script_info_map[n].get('output_dir')
        })
        subdirs = out_dirs or None
        scope_text = ', '.join('data/' + d for d in out_dirs) if subdirs else '全量 data/'

        before = {}
        try:
            self.msg_queue.put(('progress', '正在记录运行前数据快照...'))
            self.msg_queue.put(('log', '[快照] 正在记录运行前数据指纹（范围：%s）...\n' % scope_text))
            t0 = time.time()
            before = self.mixed_mod.snapshot(DATA_DIR, subdirs=subdirs)
            self.msg_queue.put(('log', '[快照] 运行前快照完成（%d 项，耗时 %.2f 秒）\n'
                                       % (len(before), time.time() - t0)))
        except Exception as exc:
            self.msg_queue.put(('log', '[警告] 运行前数据快照失败（不影响执行脚本）: %s\n' % exc))

        failed = []
        total = len(steps)
        try:
            for i, (label, cmd) in enumerate(steps, 1):
                self.msg_queue.put(('progress', '正在运行 (%d/%d): %s' % (i, total, label)))
                try:
                    rc, _out = self._run_subprocess_streaming(cmd, label)
                except Exception as exc:
                    self.msg_queue.put(('log', '[启动失败] %s 异常: %s\n' % (label, exc)))
                    rc = -1
                if rc != 0:
                    failed.append(label)
                    self.msg_queue.put(('log', '[失败] %s 退出码 %s' % (label, rc)))
        except Exception as exc:
            failed.append('未捕获异常')
            self.msg_queue.put(('log', '[严重错误] 任务调度异常终止: %s\n' % exc))

        try:
            self.msg_queue.put(('log', '\n[快照] 正在记录运行后数据并对比变动...\n'))
            t0 = time.time()
            after = self.mixed_mod.snapshot(DATA_DIR, subdirs=subdirs)
            rows = compute_diff_rows(before, after, self.script_map, self.script_info_map) if before else []
            self.msg_queue.put(('log', '[快照] 变动对比完成（耗时 %.2f 秒）\n' % (time.time() - t0)))
        except Exception as exc:
            rows = []
            self.msg_queue.put(('log', '[警告] 变动对比失败: %s\n' % exc))
        self.msg_queue.put(('diff', rows))
        self.msg_queue.put(('done', (failed, total)))

    # ------------------------- 队列轮询（主线程更新 UI） -------------------------

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.msg_queue.get_nowait()
                try:
                    if kind == 'log':
                        self._append_log(payload)
                    elif kind == 'progress':
                        self.lbl_progress.config(text=payload, foreground='#1a56db')
                    elif kind == 'diff':
                        self.diff_open_map.clear()
                        self.tree_diff.delete(*self.tree_diff.get_children())
                        for r in payload:
                            iid = self.tree_diff.insert(
                                '', tk.END, values=(r['kind'], r['dataset'], r['file'], r['wiki']),
                                tags=(r['kind'],)
                            )
                            self.diff_open_map[iid] = r.get('open_path')
                        self.lbl_diff_summary.config(text='本次变动：共 %d 项' % len(payload))
                    elif kind == 'done':
                        failed, total = payload
                        self._set_running(False, '完成：成功 %d / %d' % (total - len(failed), total))
                        if failed:
                            messagebox.showwarning('部分任务失败', '失败步骤：\n' + '\n'.join(failed) + '\n\n详情见运行日志。')
                        self._refresh_overview()
                except Exception as exc:
                    self._set_running(False, '界面更新异常（已解锁按钮）')
                    self._append_log('[界面异常] 处理消息 %s 出错: %s' % (kind, exc))
        except queue.Empty:
            pass
        finally:
            self.root.after(100, self._poll_queue)

    def _on_close(self):
        if self.worker_running:
            if not messagebox.askyesno('任务仍在运行', '后台仍有脚本正在执行，强行关闭可能导致数据文件写入不完整。\n确定要终止并退出吗？'):
                return
            proc = self.current_proc
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass
        self.root.destroy()


def main():
    os.chdir(REPO_ROOT)
    root = tk.Tk()
    StudioApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
