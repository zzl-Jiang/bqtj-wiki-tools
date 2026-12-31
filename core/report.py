"""
通用统计报告生成器。

- ReportGenerator.build_lines(...)：纯拼行函数，返回 list[str]，不打印也不写文件，方便嵌入自定义报告任意位置。
- ReportGenerator.generate(...)：薄封装，在 build_lines 基础上输出到终端并写入处理报告文件。
"""
from collections import defaultdict
from typing import Optional
import os
import datetime


def _format_ids(ids, limit=20):
    """拼接 ID 列表：超出 limit 个时才追加 ...，避免少量条目也误显示省略号。"""
    ids = [str(i) for i in ids]
    text = ', '.join(ids[:limit])
    return text + ('...' if len(ids) > limit else '')


class ReportGenerator:
    """
    通用统计报告生成器。

    接受以 name 为键的数据池（dict），生成标准统计段落（概况、分类统计、中文名重名检测、缺中文名检测）。
    调用方可以直接使用 generate 一键写报告，也可以调用 build_lines 拿行列表自行组合。
    """

    @staticmethod
    def build_lines(pool, report_prefix='数据', cn_field='cnName', group_field: Optional[str] = 'father'):
        """
        纯函数：根据数据池生成报告行列表（不含首行大标题与日期），返回 list[str]。

        参数:
            pool: dict — 以英文 name 为键的数据池
            report_prefix: str = '数据' — 统计文案中的类型名（如 '技能'、'角色'）
            cn_field: str = 'cnName' — 中文字段名
            group_field: str | None = 'father' — 分类统计字段（传 None 可跳过分类统计段）
        """
        lines = []

        # 总体概况
        lines.append(f"[总体概况] 提取{report_prefix}总数: {len(pool)} 个")

        # 分类统计（group_field=None 时跳过）
        if group_field:
            lines.append("\n[分类统计]")
            group_stats = defaultdict(int)
            for data in pool.values():
                val = data.get(group_field)
                if isinstance(val, list):
                    for v in val:
                        group_stats[str(v)] += 1
                else:
                    group_stats[str(val) if val else 'unknown'] += 1
            for g, count in sorted(group_stats.items(), key=lambda x: x[1], reverse=True):
                lines.append(f" - {g:20} : {count} 个")

        # 中文名撞名检测（跳过缺中文名的条目，避免 '[缺失中文名]' 被当成同名重复报一次）
        lines.append("\n[重名异常检测 (同一中文名对应多个英文 ID)]")
        cn_map = defaultdict(list)
        for name, data in pool.items():
            cn = data.get(cn_field)
            if cn:
                cn_map[cn].append(str(name))
        dup_count = 0
        for cn, names in cn_map.items():
            if len(names) > 1:
                dup_count += 1
                lines.append(f" [!]名称: {cn}")
                lines.append(f"     关联ID: {_format_ids(names)}")
        if dup_count == 0:
            lines.append(" [OK]未发现重名冲突。")
        else:
            lines.append(f"\n 共发现 {dup_count} 组重名{report_prefix}。")

        # 缺中文名检测
        lines.append("\n[异常数据检测]")
        missing_cn = [n for n, d in pool.items() if not d.get(cn_field)]
        if missing_cn:
            lines.append(f" [X]缺少中文名的{report_prefix} ({len(missing_cn)}个):")
            lines.append(f"    {_format_ids(missing_cn)}")
        else:
            lines.append(f" [OK]所有{report_prefix}均包含中文名。")

        return lines

    @staticmethod
    def generate(pool, output_dir, report_prefix='数据', cn_field='cnName',
                 group_field: Optional[str] = 'father', report_filename='处理报告.txt'):
        """
        薄封装：调用 build_lines 生成内容，打印到终端并写入 output_dir/report_filename。

        参数同 build_lines，额外参数 report_filename 指定输出文件名。返回报告文件路径 str。
        """
        lines = ReportGenerator.build_lines(pool, report_prefix, cn_field, group_field)

        report = [
            "=" * 50,
            f" 爆枪突击{report_prefix}处理报告 - {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "=" * 50,
            "",
        ]
        report.extend(lines)

        final_report = "\n".join(report) + "\n"
        print(final_report)

        file_path = os.path.join(output_dir, report_filename)
        os.makedirs(output_dir, exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(final_report)
        print(f"\n[报告]统计报告已保存至: {file_path}")
        return file_path
