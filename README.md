# [爆枪突击] Wiki 数据自动化处理工具库

本项目用于将 [爆枪突击] 的原始 XML 游戏数据解析、转换为适用于 [灰机 Wiki](https://bqtj.huijiwiki.com) 的 JSON 数据。Wiki 建设是仓库的主要用途；此外，仓库内的原始提取数据与解析产物也开放给社区其他独立项目自行取用（见下文「数据复用说明」与「开源协议与版权声明」）。

## 项目功能

- **游戏数据解析**：清洗并解析游戏 `.bin` XML，自动转换字段类型，输出武器、技能、物品、装备、套装等 20 余类数据；
- **Wiki 上传产物**：按数据集生成单条 JSON、带时间戳汇总 JSON 和 HuijiBot 批量更新 Excel，部分数据集仅生成纯 JSON；
- **两种运行方式**：支持命令行脚本（全量或单个）和 Tkinter 图形工作台运行。

## 目录结构

```
.
├── scripts/                # Python 处理脚本、mixed.py 全量入口、studio_gui.py 图形工作台
├── core/                   # XML 清洗、解析、类型转换与通用输出模块
├── config/                 # 类别映射、商城配置、屏蔽列表与全局版本号
├── xml/                    # 游戏原始 XML 数据（.bin，纳入 git）
├── history/                # 历史商店数据快照（纳入 git）
├── data/                   # 生成的产物目录（已加入 .gitignore，不在 git 中）
├── 启动工作台.bat           # Windows 双击启动图形工作台
├── pyproject.toml          # Python 依赖与项目配置
├── AGENTS.md               # 完整脚本清单、数据结构与开发约定（AI 工作文档）
├── LICENSE                 # 代码 MIT 许可证
├── LICENSE-DATA            # 整理数据资产 CC BY 4.0 许可说明
└── README.md               # 本文件
```

## 环境准备

1. 克隆仓库并进入目录：
   ```bash
   git clone https://github.com/zzl-Jiang/bqtj-wiki-tools
   cd bqtj-wiki-tools
   ```
2. 安装 **Python 3.9 或更高版本**，创建虚拟环境（推荐）并安装依赖：
   ```bash
   python -m venv .venv
   source .venv/bin/activate      # Linux/macOS
   .venv\Scripts\activate         # Windows
   pip install -e .
   ```

## 使用指南

### 1. 更新原始 XML 与版本号

- 仓库 `xml/` 已包含当前版本游戏数据，通常会由维护者实时更新。
- 若需要更新商城历史，先确认 `config/constant.py` 里的 `GAME_VERSION` 已改为当前游戏版本号。也可以在工作台界面里直接修改保存。

### 2. 运行数据处理

**方式一：图形工作台（推荐）**
- Windows 双击根目录 `启动工作台.bat`，或执行 `python scripts/studio_gui.py`。
- 功能：查看/修改 `GAME_VERSION`；勾选全量或部分处理器运行；查看本机各数据产物时效状态、实时日志与本次变动对照表，并一键打开产物目录。

**方式二：命令行**
```bash
# 一键全量运行数据更新
python scripts/mixed.py

# 单独运行某个处理器（示例：武器数据，输出至 data/arms/）
python scripts/parse_arms.py
```

### 3. 产物位置与上传到 Wiki

生成的文件都在本机 `data/` 目录下（不提交 git），每次运行生成带 `YYYYMMDD_HHMMSS` 时间戳的新汇总文件，不覆盖旧批次。

上传到灰机 Wiki：
1. **有 Excel 的数据集**：用灰机 Wiki 数据更新器加载最新一批的 `.xlsx` 批量上传；
2. **纯 JSON 数据集**：将最新生成的 JSON 文件内容更新到对应 `Data:` 页面。

## 数据复用说明

除 Wiki 建设外，其他爆枪突击独立项目也可自行取用本仓库数据。
- `data/` 因被 gitignore 不在仓库中，需要标准产物时可 clone 后自行运行脚本生成，或直接读取 Wiki 上的 `Data:` JSON。
- 长期接入的外部项目建议关注仓库更新，避免版本更新时上游字段调整影响线上。复用整理数据请按下方 CC BY 4.0 注明来源。

## 技术栈与代码结构

本仓库为纯 Python 工具库（Python ≥ 3.9）：使用标准库 `xml.etree.ElementTree` 解析 XML（由 `core/` 统一负责格式清洗、特殊 `<obj>` 解析、类型转换与文件写出），第三方依赖仅有 `pandas` 和 `openpyxl`（用于生成 Excel 批量表）；图形工作台基于标准库 `tkinter` 实现。

代码上分为三层：`core/` 提供通用解析与输出能力，`scripts/parse_*.py` 各自负责一类数据的提取规则，`config/` 集中维护映射字典与常量。部分 XML 不属于正式数据（如玩家投稿），由 `config/skip_files.py` 统一跳过；详细开发规范见 [AGENTS.md](AGENTS.md)。

## 开源协议与版权声明

本仓库采用「**代码与数据分开授权**」的方式：

1. **代码（MIT License，见 [LICENSE](LICENSE)）**
   - 适用于 `core/`、`scripts/` 下的处理脚本、算法与工具代码。
   - 你可以自由使用、复制、修改、合并、再分发甚至用于商业软件，只需在副本或重要部分中保留原 MIT 版权声明与许可声明即可。

2. **整理后的数据资产（CC BY 4.0，见 [LICENSE-DATA](LICENSE-DATA)）**
   - 适用于 `history/shop/` 等纳入仓库的清洗后快照、脚本生成的结构化 JSON 数据集以及社区维护的映射整理成果。
   - **允许自由共享、修改、再分发（含商业用途）**，唯一核心义务是**署名**（注明来源仓库链接，并说明是否做过修改；给出链接方式合理即可）。
   - 署名建议格式：
     > 数据来源：爆枪突击 Wiki 数据自动化处理工具库（https://github.com/zzl-Jiang/bqtj-wiki-tools），基于 CC BY 4.0 许可使用

3. **游戏原始素材与权利边界声明**
   - 游戏名称、道具/武器/技能名称、数值设定以及 `xml/` 中的原始游戏提取数据，其知识产权归原游戏开发商/运营商所有。**本仓库不主张上述原始游戏内容的版权，也无权对其授予许可。**
   - 本仓库的所有许可仅覆盖贡献者依法享有权利的代码与数据整理成果。本仓库为玩家社区自发维护的非官方项目，与游戏官方无隶属关系。
   - 请确保你的使用方式遵守相关法律法规与平台规则，不用于违法用途。

## 贡献与反馈

如果你在处理数据过程中发现字段缺失或解析错误，请：
1. 提交 Issue 描述问题
2. 或修改对应脚本中的解析逻辑并提交 Pull Request

---

**维护者**：Nai He / 安卡ankana　（爆枪突击 Wiki 编辑团队）
