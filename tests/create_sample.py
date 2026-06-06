"""创建示例输入 Excel 文件"""

import sys
import os

# 添加项目根目录到 Python 路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill

HEADER_FONT = Font(name="微软雅黑", bold=True, size=11)
HEADER_FILL = PatternFill(start_color="D9E2F3", end_color="D9E2F3", fill_type="solid")
DATA_FONT = Font(name="微软雅黑", size=10)
CENTER = Alignment(horizontal="center", vertical="center")

HEADERS = [
    "版本号",
    "需求/问题名称",
    "模块",
    "研发人员",
    "工作量（人日）",
    "研发开始时间",
    "测试工作量（人日）",
    "优先级",
]

DATA = [
    # 首页改版 - 3个研发, 优先级1
    ["V2.5", "首页改版", "DNS", "张三", 5, "2026-05-11", 3, 1],
    ["V2.5", "首页改版", "Maple", "李四", 3, "2026-05-11", "", 1],
    ["V2.5", "首页改版", "前端", "王五", 4, "2026-05-11", "", 1],
    # 搜索优化 - 2个研发, 优先级2
    ["V2.5", "搜索优化", "DNS", "张三", 2, "", 2, 2],
    ["V2.5", "搜索优化", "前端", "王五", 4, "", "", 2],
    # 个人中心 - 1个研发, 优先级3
    ["V2.5", "个人中心", "DNS", "张三", 4, "", 3, 3],
    # 消息推送 - V3.0, 3个研发, 优先级4
    ["V3.0", "消息推送", "DNS", "张三", 3, "", 2, 4],
    ["V3.0", "消息推送", "Maple", "赵六", 5, "2026-05-20", "", 4],
    ["V3.0", "消息推送", "前端", "王五", 3, "2026-05-20", "", 4],
    # 数据报表 - 大测试量需求（>=14）, 优先级5
    ["V3.0", "数据报表", "DNS", "张三", 6, "", 15, 5],
    ["V3.0", "数据报表", "前端", "王五", 5, "", "", 5],
]


def create_sample_input(output_path: str) -> None:
    """创建示例输入文件"""
    wb = Workbook()
    ws = wb.active
    ws.title = "排期输入"

    # 写入表头
    for col_idx, header in enumerate(HEADERS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = CENTER

    # 写入数据
    for row_idx, row_data in enumerate(DATA, start=2):
        for col_idx, value in enumerate(row_data, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.font = DATA_FONT
            cell.alignment = CENTER

    # 设置列宽
    col_widths = [10, 16, 10, 10, 14, 16, 16, 10]
    from openpyxl.utils import get_column_letter
    for i, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width

    # 冻结首行
    ws.freeze_panes = "A2"

    wb.save(output_path)
    print(f"✅ 示例输入文件已创建: {output_path}")
    print(f"   • 共 {len(DATA)} 条记录")
    print(f"   • 涉及研发: 张三, 李四, 王五, 赵六")
    print(f"   • 需求: 首页改版, 搜索优化, 个人中心, 消息推送, 数据报表")
    print(f"   • 版本: V2.5, V3.0")


if __name__ == "__main__":
    create_sample_input("./tests/示例输入.xlsx")
