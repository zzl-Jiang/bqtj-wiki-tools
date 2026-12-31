# 项目开发指导（AGENTS.md）

本文档为 AI 编程助手（Codex、Claude Code 等）提供在本仓库中工作时的指导。本文件是本仓库唯一的 AI 指导正文来源，修改项目规则时请只修改本文件。

## 重要限制

**所有输出必须使用中文。**

## 项目概述

爆枪突击 Wiki 数据处理工具库 - 用于处理游戏 XML 数据并转换为 灰机 Wiki (Huiji Wiki) 所需的 JSON 格式的 Python 工具。

## 架构设计

本项目采用三层架构：

```
core/        - XML 解析与转换工具类
config/      - 映射配置（如武器类别映射）
scripts/     - 数据处理器入口
xml/         - 源 XML 游戏数据文件（纳入 git 管理）
history/     - 历史归档中间数据（history/shop/ 商城精简快照，纳入 git 管理）
data/        - 生成的输出文件（JSON + Excel，已加入 gitignore）
  <type>/        - 需要 Excel 批量上传的处理器（arms、skills、things 等）
  others/<type>/ - 只导出纯 JSON、不生成 Excel 的处理器
                   （active、askgift、blackmarket、death、head、shop、outfit、peak、property、thingscompose、wilder）
```

### 核心模块 (`core/`)

- `XmlCleaner` ([cleaner.py](core/cleaner.py)) - 预处理原始 XML，修复格式问题（属性间缺少空格、头部格式错误）后再进行解析
- `XmlParser` ([parser.py](core/parser.py)) - 递归将 XML 转换为 Python 字典；处理包含嵌入式 JSON 的特殊 `<obj>` 标签
- `ValueConverter` ([converter.py](core/converter.py)) - 基于字段命名约定的智能类型转换：
  - 以 `B` 结尾的字段 → 布尔值
  - 以 `Arr` 结尾的字段 → 列表
  - 以 `0x` 开头的值 → 保留为十六进制字符串（颜色值）
  - Python 字典字面量（`{'key': value}`）→ dict 对象
  - 数字字符串 → 整数/浮点数
- `parse_gift_text` / `parse_gift_element` / `extract_gifts` ([gift.py](core/gift.py)) - 通用 gift 解析（分号位置表对齐官方 `GiftAddDefine.pro_arr2`），所有 `<gift>` 解析统一调用此模块

### 脚本 (`scripts/`)

每个脚本都是针对特定数据类型的独立处理器：

- `parse_arms.py` - 从 XML 处理武器数据，输出：
  - 独立 JSON 文件（`data/arms/json/*.json`）
  - 汇总 JSON 文件（`data/arms/武器数据汇总_*.json`）
  - 专门为Module:ArmsItem使用的 JSON 文件（`data/arms/ArmsItemData.json`）
  - Excel 更新表，包含ArmsItemData.json（`data/arms/武器数据更新_*.xlsx`）
- `parse_skills.py` - 处理具有 father/skill 层级结构的技能数据，包含重名检测、报告功能，以及为 Module:SkillItem 专用的 SkillsItemData.json
- `parse_things.py` - 处理物品数据（碎片、材料等），支持 gift 等特殊子标签解析，包含重名检测、报告功能和武器碎片自动补丁
- `patch_things.py` - 兼容入口，直接调用 parse_things.py 的完整流程，并处理ItemData与熔炼相关的SmeltData
- `parse_thingscompose.py` - 处理物品合成配方数据，从 thingsComposeClass 提取 `<data>` → `<things>` → `<must>`（备选材料方案）→ `<gift>`，以配方 `name` 为顶层键输出单个 `thingsCompose.json`（产物为 `giftType`（缺省 `things`）+ `name`），含报告功能
- `parse_body.py` - 处理角色数据，支持嵌套的 hurtArr 攻击数据解析，包含重名检测和报告功能，并处理ItemData
- `parse_equip.py` - 处理装备数据（饰品、护盾、载具、副手），支持自闭合属性型和含子元素型，包含重名检测、报告功能，以及为 Module:WeaponsItem 专用的 WeaponsItemData.json
- `parse_bullet.py` - 处理非武器子弹数据（英雄技能子弹、载具子弹、敌方子弹等），通过 bodyImgRange/allImgRange 排除武器子弹，包含重名检测和报告功能
- `parse_suit.py` - 处理套装数据，从 gather → father → image 层级提取套装定义，基于 gather 的 cnName 挂载分类，包含重名检测和报告功能
- `parse_fashion.py` - 处理时装数据，从 fashionClass.bin 提取所有时装条目，独立输出 JSON + Excel文件
- `parse_parts.py` - 处理零件数据，从 partsClass.bin 提取所有零件条目，按 name 去后缀分组输出独立 JSON + Excel，包含专门为 Module:PartsItem 使用的 PartsItemData.json
- `parse_achieve.py` - 处理成就数据，从 gather → father → achieve 三层嵌套提取成就定义，支持 gift（11字段含 pro/sp）和 condition 解析，包含重名检测和报告功能
- `parse_active.py` - 处理活跃度数据，从 task/gift 两类容器提取活跃任务和奖励档位，支持嵌套 gift 子标签解析，统一输出单个 active.json
- `parse_askgift.py` - 处理问答/额外奖励数据，从 `askGiftClass.bin` 的 `<data>` → 容器 → `<one>` 提取各奖励组（按 `name` 为顶层键聚合为对象，块内含 `cnName` 与 `gift` 列表，gift 解析为 `type/name/num`），含重名检测和报告功能，输出单个 `askGift.json`
- `parse_world_map.py` - 处理世界地图数据，从 father → place 两层结构提取地图定义，支持 levelArr 嵌套解析和坐标、标签列表
- `parse_wilder.py` - 处理秘境数据，从 wilderClass 提取 father → body → drop 结构，全量保留 XML 属性后按区域分组合并输出单个 wilderLevel.json
- `parse_unend.py` - 处理虚天塔数据，从 unendEnemyClass 提取每层出场角色（father name="unend" 下的 body，按名称+权重解析），从 unendProClass 提取点数 pro，输出 unendEnemy.json + unendPro.json
- `parse_death.py` - 处理肉鸽模式数据，从 deathUnlockClass 提取解锁项、从 deathMapListClass 提取地图列表（father name="deathMap"），输出 deathUnlock.json + deathMapList.json
- `parse_peak.py` - 处理巅峰等级数据，从 peakExpClass 提取各等级所需经验（换行数字，支持科学计数法）、从 peakProClass 提取属性词条，输出 peakExp.json + peakPro.json
- `parse_outfit.py` - 处理套件数据，从 outfitClass 提取 `<one>`（套件）及其 `<must>`（装备要求）条件，输出 Outfit.json
- `parse_head.py` - 处理称号数据，从 headClass 按 father 分组提取 `<head>`（含 condition / addObjJson）输出 head.json；同时从 headHonorClass 提取荣誉值档位输出 headHonor.json
- `parse_shop.py` - 处理商城数据：当前商店读取 `xml/` 去掉 data/father 外壳、`@` 前缀与 labelArr，拍平 type 分组直接归入 goods（剔除注释/CDATA 及商品上的 otherArr/propId/chooseNumB；商店内 priceType 统一时删去商品级重复 priceType），以商店 `name` 为顶层键聚合为对象（块内去重 `name`，满足灰机 JSON 顶层须为 `{}` 的要求）输出带时间戳的 ShopData_YYYYMMDD_HHMMSS.json（不覆盖旧批次）至 `data/others/shop/`；历史部分读取 `history/shop/` 快照（默认按 `historyMinBuild=2702` 仅取 27.02 起数据）聚合为按 priceType 分类的对象（组内共享 priceType 不重复写，name/price 等 + versions 版本区间；仅相邻有数据版本（同大版本十分位相差<=1 或跨大版本 9->0 交界）连成区间，否则记单独版本）输出带时间戳的 ShopHistory_YYYYMMDD_HHMMSS.json
- `update_shop_history.py` - 商城历史增量入库维护脚本（在 `mixed.py` 的 `PRE_MAINTENANCE_SCRIPTS` 中，随 `mixed.py` 于 parse_shop 之前自动运行（mixed 调用时传 --no-refresh，由 parse_shop 统一生成 data 产物））：读取 `config/constant.py` 的 `GAME_VERSION` 将当前 `xml/` 商城快照按内容哈希去重写入 `history/shop/` 并刷新 wiki 产物（全库快照查重幂等；若 `GAME_VERSION` 未随新版本修改导致同版本冲突，默认拒绝覆盖并提示而不中断 mixed）
- `mixed.py` - 全量运行入口，自动发现 scripts/ 下所有 parse_*.py 并按依赖顺序运行（parse_arms、parse_suit 提前，其余按字母序，前置执行 `PRE_MAINTENANCE_SCRIPTS` 中的维护脚本）；运行结束后与「上一版本」的 data 输出做对比，输出各数据集变动报告
- `studio_gui.py` - 基于标准库 Tkinter 的桌面工作台（非 `parse_` 前缀、不声明 `OUTPUT_DIR`，不参与 `mixed.py` 自动发现）：版本号查看/保存、勾选运行各 parse_* 子进程（自动补齐依赖顺序；勾选 `parse_shop` 时自动前置执行 `update_shop_history --no-refresh`）、数据产物时效状态与本次变动对照展示

## 常用命令

### 运行处理器

```bash
# 处理武器数据（输出至 data/arms/）
python scripts/parse_arms.py

# 处理技能数据（输出至 data/skills/）
python scripts/parse_skills.py

# 处理物品数据（含武器碎片自动补丁，输出至 data/things/）
# 如需完整补丁效果，请先运行 parse_arms.py 生成武器数据
python scripts/parse_things.py

# 处理物品合成配方数据（输出至 data/others/thingscompose/）
python scripts/parse_thingscompose.py

# 处理角色数据（输出至 data/body/）
python scripts/parse_body.py

# 处理套装数据（输出至 data/suit/）
python scripts/parse_suit.py

# 处理装备数据（输出至 data/equip/）
python scripts/parse_equip.py

# 处理时装数据（输出至 data/fashion/）
python scripts/parse_fashion.py

# 处理非武器子弹数据（输出至 data/bullet/）
python scripts/parse_bullet.py

# 处理特殊/稀有零件数据（输出至 data/parts/）
python scripts/parse_parts.py

# 处理成就数据（输出至 data/achieve/）
python scripts/parse_achieve.py

# 处理活跃度数据（输出至 data/others/active/）
python scripts/parse_active.py

# 处理世界地图数据（输出至 data/worldMap/）
python scripts/parse_world_map.py

# 处理秘境数据（输出至 data/others/wilder/）
python scripts/parse_wilder.py

# 处理虚天塔数据（输出至 data/unend/）
python scripts/parse_unend.py

# 处理神秘商人数据（输出至 data/others/blackmarket/）
python scripts/parse_blackmarket.py

# 处理肉鸽模式数据（输出至 data/others/death/）
python scripts/parse_death.py

# 处理巅峰等级数据（输出至 data/others/peak/）
python scripts/parse_peak.py

# 处理套件数据（输出至 data/others/outfit/）
python scripts/parse_outfit.py

# 处理属性数据（输出至 data/others/property/）
python scripts/parse_property.py

# 处理称号数据（输出至 data/others/head/）
python scripts/parse_head.py

# 处理商城数据（输出至 data/others/shop/）
python scripts/parse_shop.py

# 商城历史增量维护（随 mixed.py 自动执行；版本号在 config/constant.py 的 GAME_VERSION 手动维护，改完跑 mixed.py 即可）
python scripts/update_shop_history.py
python scripts/update_shop_history.py --dry-run   # 预演

# 全量运行所有处理器（自动发现脚本并按依赖顺序执行，结束后输出数据变动对比）
python scripts/mixed.py

# 启动 Tkinter 图形工作台（或双击根目录「启动工作台.bat」）
python scripts/studio_gui.py
```

### 环境配置

```bash
# 创建虚拟环境（.venv/ 已存在）
python -m venv .venv
source .venv/bin/activate  # Linux/macOS
.venv\Scripts\activate     # Windows

# 以可编辑模式安装
pip install -e .
```

## 关键约定

### XML 文件格式

源文件使用 `.bin` 扩展名（而非 `.xml`），但内容实际为 XML 格式。它们存放在 `xml/` 目录中并纳入 git 管理。

### 数据结构模式

- **武器**：存储在 `<father type="...">` → `<bullet>` 节点下；通过存在 `bodyImgRange` 或 `allImgRange` 子元素来识别武器
- **技能**：存储在 `<father name="...">` → `<skill>` 节点下
- **物品**：存储在 `<father>` → `<things>` 节点下
- **角色**：存储在 `<father name="..." cnName="...">` → `<body>` 节点下，含嵌套的 `<hurtArr>` 攻击数据
- **套装**：存储在 `<gather cnName="...">` → `<father name="...">` → `<image>` 节点下（最多4个部件: head/coat/pants/belt）
- **装备**：存储在 `<father>` → `<equip>` 节点下。三种形态：副手（自闭合，属性含 baseLabel/lv）、护盾饰品（自闭合，属性含 baseLabel/maxLv）、载具（含子元素如 main/sub/addObjJson）
- **子弹（非武器）**：存储在 `<father>` → `<bullet>` 节点下。通过检测 bodyImgRange/allImgRange 来排除武器子弹
- **时装**：存储在 `fashionClass.bin` 的 `<father name="fashion">` → `<image>` 节点下，每个 image 是独立的时装条目
- **零件**：存储在 `partsClass.bin` 的 `<father name="parts">` → `<things>` 节点下
- **成就**：存储在 `<gather name="..." cnName="...">` → `<father>` → `<achieve>` 三层嵌套下。achieve 含 `<gift>`（分号分隔字符串）、`<condition>`（属性型）、`<description>`（文本型）子元素
- **活跃度**：存储在 `<data>` → `<task>`/`<gift>` → `<one>` 两层结构下。task/one 为自闭合任务条目，gift/one 含嵌套 `<gift>` 子标签（奖励列表）
- **物品合成（thingsCompose）**：存储在 `<data>` → `<things>` → `<must>` → `<gift>` 下（无 father 包裹）。每个 `<things>` 是一条配方（属性含 `mustLv`/`giftType`/`all`/`week`），产物由 `giftType`（缺省 `things`）+ `name` 决定；每个 `<must>` 是一套可切换的备选材料方案，组内 `<gift>` 为同套共同消耗的材料
- **世界地图**：存储在 `<father name="...">` → `<place>` 两层结构下。place 含坐标（pointer/point）、标签列表（labelArr）、修罗技能（demSkillArr）等子元素
- **秘境**：存储在 `<father name="..." cnName="...">` → `<body>` → `<drop>` → `<gift>` 四层嵌套下。body 为秘境首领，drop 含掉落物品（gift 格式 type;name;num），drop 自身还带 cnName/pro/d0~d7/num/noDropMax 等全部属性，均原样保留
- **神秘商人**：存储在blackMarketThingsClass → `<blackMarketThings>`、blackMarketPriceClass → `<father name="blackMartket">`的相关文件下。
- **套件**：存储在 outfitClass 的 `<data>` → `<one>`（套件）→ `<must>`（装备要求，含 type/partType/colorArr/nameArr/lv）结构下
- **称号**：存储在 headClass 的 `<father name/cnName>` → `<head>` 结构下，head 含 `<condition>`（属性型）与 `<addObjJson>`（单引号字典字面量）子标签
- **称号荣誉值**：存储在 headHonorClass 的 `<honor min="..." addObjJson="..."/>` 自闭合节点下（单引号字典在属性中）

### XML 屏蔽列表

部分 XML 不属于游戏正式数据（玩家投稿作品），所有处理器扫描时必须跳过。
屏蔽列表在 [config/skip_files.py](config/skip_files.py) 中通过 `SKIP_XML_KEYWORDS` 维护，只记录文件名关键片段（不含数字前缀和 `Class` 后缀，因为它们随版本变动）。

调用 `is_skipped_xml(filename)` 判断是否跳过。所有 `os.walk` 扫描循环应在 `file.endswith('.bin')` 处一并判断，glob 定向查找结果也需过滤。

### 输出格式

- **独立 JSON 文件**：以实体的 `name` 字段命名，存放在 `data/<type>/json/`
- **汇总 JSON 文件**：所有实体合并为一个数组，`data/<type>/<类型>数据汇总_*.json`
- **Excel 批量文件**：生成时附带时间戳，用于 HuijiBot 批量上传，存放在 `data/<type>/`
- **纯 JSON 处理器**：不生成 Excel 的处理器（active、askgift、blackmarket、death、head、shop、outfit、peak、property、thingscompose、wilder）输出到 `data/others/<type>/`
- **Gift 统一约定**：所有 `<gift>` 子标签统一由 `core/gift.py` 解析，以 `gift` 键挂载为**数组**（无 `<gift>` 则不写该键）；只保留 XML 中显式出现的字段与属性（不写默认值，默认值由下游补全），`num/pro/sp/showLv` 为数值、`tipB` 为布尔，其余（含 `color`/`lv`）为字符串

### 版本变动检测

`mixed.py` 全量运行后会与「上一版本」的 data 输出做对比，便于定位哪些数据需要手动更新：

- 运行前对 `data/` 做一次内容指纹快照（遍历 `.json`，按文件原始字节计算 MD5；工作台只快照本次勾选脚本对应的 `OUTPUT_DIR` 子目录）
- 文件名中的时间戳（`_YYYYMMDD_HHMMSS`）在对比时统一归一化为 `_<TS>`，避免每次运行都误报为新增
- 同一归一化路径存在多份时，只取修改时间最新的文件
- 运行结束后重新快照并对比，按数据集分组输出「新增 / 修改 / 移除」
- 数据集目录通过各 `parse_*.py` 中声明的 `OUTPUT_DIR` 反查对应脚本名
- 首次运行（`data/` 无上一版本数据）时跳过对比，不输出任何内容

### 类别映射

武器类别在 [config/arm_map.py](config/arm_map.py) 中通过 `CATEGORY_MAP` 字典手动映射，因为游戏数据缺乏可靠的类别元数据。

套装类别在 [config/suit_map.py](config/suit_map.py) 中通过 `GATHER_SUIT_MAP` 字典映射，基于 gather 标签的 cnName 属性判定分类。无 cnName 的 gather 默认为"普通套装"。

属性词条后缀在 [config/pro_map.py](config/pro_map.py) 中通过 `SUFFIX_MAP` 字典映射，用于补全 medelPropertyClass 等缺失中文名的带后缀属性（如 `dpsMul_rifle` → `战斗力/火炮`）。补全时优先查找 equipRangeClass、suitPropertyClass 的中英文对照。

XML 屏蔽列表在 [config/skip_files.py](config/skip_files.py) 中通过 `SKIP_XML_KEYWORDS` 维护，详见「XML 屏蔽列表」章节。

## 数据水合说明

部分 things 数据（如武器碎片）在 XML 中只有基础定义，游戏运行时通过 AS3 代码水合生成完整数据。Wiki 无法运行时水合，因此 `parse_things.py` 在提取完成后会自动进行静态补丁：

**补丁逻辑**：
- 黑色武器碎片（blackChip）：匹配 arms 数据，补全 `itemsLevel`、`smeltD`、`btnList`、`iconUrl`
- 稀有武器碎片（rareChip）：补全描述、`smeltD`、`btnList`
- 自动生成武器缺少的稀有碎片条目

**注意**：如需完整补丁效果，请先运行 `parse_arms.py` 生成武器数据。

## 注意事项

- `data/` 目录已加入 gitignore - 生成的文件不应提交
- XML 文件常存在格式问题（属性间缺少空格），由 `XmlCleaner` 处理
- 本项目使用 `pandas` 生成 Excel，使用 `xml.etree.ElementTree` 解析 XML
