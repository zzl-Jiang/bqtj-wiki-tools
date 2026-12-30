"""
商城数据来源配置

用于仓库内商城数据处理器（如 scripts/parse_shop.py），读取 history/shop/ 中间快照与 xml/ 当前数据生成 wiki 输出。
外部离线原始提取脚本（位于 json/archive/shop/）不依赖本文件，只按 XML 后缀抽取原始商品。

group 分类说明：
  mall         - 商城系统内的商店（含古早遗留的积分商店）
  eventExchange- 限时活动兑换商城（活动币限时兑换奖励）
  directBuy    - 非商城界面的弹窗直购商品（不走商城，展示获取途径时不应写成“在商城购买”）
  deprecated   - 开发者遗留的废弃残留文件，无实际参考意义（wikiExport=False，仅留档备查）
"""

# 按来源 key 顺序排列；key 与游戏 XML 的 Class 名一致
SHOP_SOURCES = {
    # 7 个主商店
    'goodsClass':       {'shop': 'goods',         'group': 'mall',          'label': '普通商店',     'wikiExport': True,  'suffix': 'XMLOut_goodsClass.bin'},
    'anniCoinClass':    {'shop': 'anniCoin',      'group': 'mall',          'label': '纪念币商店',   'wikiExport': True,  'suffix': 'XMLOut_anniCoinClass.bin'},
    'demBallClass':     {'shop': 'demBall',       'group': 'mall',          'label': '万能球商店',   'wikiExport': True,  'suffix': 'XMLOut_demBallClass.bin'},
    'tenCoinClass':     {'shop': 'tenCoin',       'group': 'mall',          'label': '十年币商店',   'wikiExport': True,  'suffix': 'XMLOut_tenCoinClass.bin'},
    'partsCoinClass':   {'shop': 'partsCoin',     'group': 'mall',          'label': '零件券商店',   'wikiExport': True,  'suffix': 'XMLOut_partsCoinClass.bin'},
    'arenaStampClass':  {'shop': 'arenaStamp',    'group': 'mall',          'label': '竞技场兑换',   'wikiExport': True,  'suffix': 'XMLOut_arenaStampClass.bin'},
    'exploitCardsClass': {'shop': 'exploitCards', 'group': 'mall',          'label': '功勋商店',     'wikiExport': True,  'suffix': 'XMLOut_exploitCardsClass.bin'},

    # 积分商店：古早版本竞技场产物，现在积分已无获取渠道（仍是商城商店，但展示时需注意货币现状）
    'scoreGoodsClass':  {'shop': 'score',         'group': 'mall',          'label': '积分商店',     'wikiExport': True,  'note': '古早竞技场产物，当前积分已无获取渠道', 'suffix': 'XMLOut_scoreGoodsClass.bin'},

    # 限时活动兑换商城：参加限时活动获取活动币，活动期间兑换奖励
    'activeGoodsClass': {'shop': 'activeGoods',   'group': 'eventExchange', 'label': '限时活动兑换', 'wikiExport': True,  'note': '限时活动获取活动币并在活动期间兑换奖励，活动随版本更迭', 'suffix': 'XMLOut_activeGoodsClass.bin'},

    # 非商城界面的弹窗直购商品：如尸宠界面点击“+”号弹窗扩容槽位，不在商城中显示
    'otherGoodsClass':  {'shop': 'directBuy',     'group': 'directBuy',     'label': '界面直购商品', 'wikiExport': True,  'note': '在非商城系统界面通过弹窗直接购买（如尸宠槽位扩容），不应描述为“在商城购买”', 'suffix': 'XMLOut_otherGoodsClass.bin'},

    # 废弃残留文件：疑似作者遗忘的旧商品残留数据，仅留档，不输出到 wiki
    'goodsDelClass':    {'shop': 'goodsDel',      'group': 'deprecated',    'label': '废弃旧商品残留', 'wikiExport': False, 'note': '疑似开发者遗忘的文件，存已删除的旧商品数据，无实际意义', 'suffix': 'XMLOut_goodsDelClass.bin'},
}

# 商城 wiki 输出行为开关
SHOP_OUTPUT = {
    # 当前商城文件名前缀（生成 ShopData_YYYYMMDD_HHMMSS.json，带时间戳不覆盖旧文件）
    'currentFilePrefix': 'ShopData',
    # 历史商城文件名前缀（生成 ShopHistory_YYYYMMDD_HHMMSS.json，带时间戳不覆盖旧文件）
    'historyFilePrefix': 'ShopHistory',
    # 历史统计只采用该构建号及以后的版本（2702 对应官方版本 27.02；更早抽样不连贯的版本仍保留在 history/shop/ 快照中，不纳入 wiki 历史）
    'historyMinBuild': 2702,
}
