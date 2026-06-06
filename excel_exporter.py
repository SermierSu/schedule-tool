"""排期工具 — Excel 输出（重构版）"""

from datetime import date
from typing import Optional

from openpyxl import Workbook
from openpyxl.styles import (
    Alignment, Border, Font, PatternFill, Side, numbers,
)
from openpyxl.utils import get_column_letter

from models import Task, ScheduleResult
from config import OUTPUT_COLUMNS


# ── 样式定义 ─────────────────────────────────────

HEADER_FONT = Font(name="微软雅黑", bold=True, size=11, color="FFFFFF")
HEADER_FILL = PatternFill(start_color="2F5496", end_color="2F5496", fill_type="solid")
HEADER_ALIGNMENT = Alignment(horizontal="center", vertical="center", wrap_text=True)

DATA_FONT = Font(name="微软雅黑", size=10)
DATA_ALIGNMENT = Alignment(horizontal="center", vertical="center")
DATA_ALIGNMENT_LEFT = Alignment(horizontal="left", vertical="center")

RED_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
RED_FONT = Font(name="微软雅黑", size=10, color="9C0006")
YELLOW_FILL = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
YELLOW_FONT = Font(name="微软雅黑", size=10, color="9C6500")
BLUE_FILL = PatternFill(start_color="BDD7EE", end_color="BDD7EE", fill_type="solid")

THIN_BORDER = Border(
    left=Side(style="thin"),
    right=Side(style="thin"),
    top=Side(style="thin"),
    bottom=Side(style="thin"),
)

GROUP_FILLS = [
    PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid"),
    PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid"),
]


# ── 日期格式化 ──────────────────────────────────────

def _fmt_date(d: Optional[date]) -> str:
    """格式化日期为 MM/DD"""
    if d is None:
        return ""
    return d.strftime("%m/%d")


# ── 交付时间计算 ────────────────────────────────────

def _compute_delivery_date(
    test_end: Optional[date],
    cal,
    delivery_offset: int,
) -> Optional[date]:
    """
    计算交付时间 = 完成测试时间 + delivery_offset 个工作日

    :param test_end:        完成测试时间
    :param cal:             日历实例（需支持 advance_working_days）
    :param delivery_offset:  交付延迟工作日数
    :return: 交付时间或 None
    """
    if test_end is None:
        return None
    return cal.advance_working_days(test_end, delivery_offset)


# ── 行数据构建 ────────────────────────────────────

def _get_column_values(
    tasks: list[Task],
    delivery_offset: Optional[int] = None,
    cal=None,
) -> tuple[list[list], Optional[list[str]]]:
    """
    将 Task 列表转换为输出表格行数据

    :return: (rows, extra_columns)
        - rows: 主表行数据
        - extra_columns: 额外列名列表（如 ["交付时间"]）
    """
    extra_columns: list[str] = []
    has_delivery = delivery_offset is not None and delivery_offset > 0

    if has_delivery:
        extra_columns = ["交付时间"]

    rows = []
    for t in tasks:
        # 模式判定
        is_pure_dev = t.dev_workload > 0 and (t.test_workload == 0 or t.test_workload is None)
        is_pure_test = t.dev_workload == 0 and (t.test_workload or 0) > 0

        test_actual_duration = ""
        if t.test_start and t.test_end and not is_pure_dev:
            test_actual_duration = str(t.test_actual_duration) if t.test_actual_duration else ""

        # 交付时间
        delivery_str = ""
        if has_delivery and cal is not None and not is_pure_dev:
            dd = _compute_delivery_date(t.test_end, cal, delivery_offset)
            delivery_str = _fmt_date(dd)

        # ── 列值：纯研发的测试列、纯测试的研发人员列显示「-」──
        row = [
            t.version or "",
            t.requirement,
            t.module,
            t.developer if not is_pure_test else "-",
            t.dev_workload if t.dev_workload else "",
            _fmt_date(t.actual_dev_start),
            _fmt_date(t.handover_date),
            t.test_workload if t.test_workload else "",
            _fmt_date(t.earliest_test_date),
            _fmt_date(t.test_start) if not is_pure_dev else "-",
            _fmt_date(t.test_end) if not is_pure_dev else "-",
            test_actual_duration if not is_pure_dev else "-",
            t.test_assignee or "" if not is_pure_dev else "-",
            t.test_internal_split or "" if not is_pure_dev else "-",
            t.priority if t.priority is not None else "",
        ]

        if has_delivery:
            row.append(delivery_str)

        rows.append(row)

    return rows, extra_columns


# ── 需求摘要 ──────────────────────────────────────

def _get_summary_rows(tasks: list[Task]) -> list[dict]:
    """生成每个需求的摘要信息"""
    req_map: dict[str, dict] = {}
    for t in tasks:
        if t.requirement not in req_map:
            req_map[t.requirement] = {
                "name": t.requirement,
                "dev_timelines": [],
                "test_timeline": "",
            }

        if t.actual_dev_start and t.handover_date:
            dev_label = t.developer if t.developer else "(纯测试)"
            req_map[t.requirement]["dev_timelines"].append(
                f"{dev_label}({t.module}):{_fmt_date(t.actual_dev_start)}-{_fmt_date(t.handover_date)}"
            )

        if t.test_start and t.test_end:
            req_map[t.requirement]["test_timeline"] = (
                f"{_fmt_date(t.test_start)}-{_fmt_date(t.test_end)}"
            )

    summaries = list(req_map.values())
    # 按需求在原始表格中的出现顺序排序
    seen = set()
    ordered = []
    for t in tasks:
        if t.requirement not in seen:
            seen.add(t.requirement)
            summaries_dict = {s["name"]: s for s in summaries}
            ordered.append(summaries_dict[t.requirement])
    return ordered


# ── 主导出函数 ────────────────────────────────────

def export_excel(
    result: ScheduleResult,
    output_path: str,
    cal=None,
    delivery_offset: Optional[int] = None,
) -> None:
    """
    导出排期结果为 Excel 文件

    :param result:            排期结果
    :param output_path:       输出文件路径
    :param cal:               日历实例（用于计算交付时间）
    :param delivery_offset:   交付延迟工作日数（None=不输出交付列）
    """
    wb = Workbook()

    # ── 确定输出列 ────────────────────────────────
    has_delivery = delivery_offset is not None and delivery_offset > 0
    output_columns = list(OUTPUT_COLUMNS)
    if has_delivery:
        output_columns = output_columns + ["交付时间"]

    num_columns = len(output_columns)

    # ── Sheet 1: 排期总览 ────────────────────────
    ws = wb.active
    ws.title = "排期总览"

    tasks = result.tasks

    # 写入表头
    for col_idx, col_name in enumerate(output_columns, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGNMENT
        cell.border = THIN_BORDER

    # 设置列宽（动态适配）
    base_widths = [10, 20, 10, 10, 14, 14, 12, 14, 14, 14, 14, 16, 14, 18, 10]
    if has_delivery:
        base_widths = base_widths + [14]
    for i, width in enumerate(base_widths[:num_columns], start=1):
        ws.column_dimensions[get_column_letter(i)].width = width

    # 写入数据
    data_rows, _ = _get_column_values(
        tasks, delivery_offset=delivery_offset, cal=cal,
    )
    last_group_req = None
    group_index = -1

    for row_idx, row_data in enumerate(data_rows, start=2):
        # 交替分组颜色
        req_name = row_data[1]
        if req_name != last_group_req:
            last_group_req = req_name
            group_index += 1

        current_fill = GROUP_FILLS[group_index % 2]

        for col_idx, value in enumerate(row_data, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.font = DATA_FONT
            cell.alignment = DATA_ALIGNMENT if col_idx != 2 else DATA_ALIGNMENT_LEFT
            cell.fill = current_fill
            cell.border = THIN_BORDER

    # ── 条件格式：黄色标记日期被调整 ────────
    data_end_row = len(data_rows) + 1

    for row_idx in range(2, data_end_row + 1):
        task_idx = row_idx - 2
        if task_idx < len(tasks):
            t = tasks[task_idx]
            if t.is_manually_set and t.dev_start and t.actual_dev_start:
                if t.dev_start != t.actual_dev_start:
                    for col_idx in [1, 2, 6]:
                        cell = ws.cell(row=row_idx, column=col_idx)
                        cell.fill = YELLOW_FILL
                        cell.font = YELLOW_FONT

    # ── 文字摘要区域 ─────────────────────────────
    summary_start_row = data_end_row + 3
    ws.cell(
        row=summary_start_row, column=1, value="📋 需求时间摘要"
    ).font = Font(name="微软雅黑", bold=True, size=12)

    summary_header_row = summary_start_row + 1
    summary_headers = ["需求名称", "研发时间线", "测试时间线"]
    for col_idx, header in enumerate(summary_headers, start=1):
        cell = ws.cell(row=summary_header_row, column=col_idx, value=header)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = HEADER_ALIGNMENT
        cell.border = THIN_BORDER

    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 60
    ws.column_dimensions["C"].width = 25

    summaries = _get_summary_rows(tasks)
    for i, s in enumerate(summaries):
        row = summary_header_row + 1 + i
        ws.cell(row=row, column=1, value=s["name"]).font = DATA_FONT
        ws.cell(row=row, column=1).border = THIN_BORDER
        ws.cell(row=row, column=1).alignment = DATA_ALIGNMENT_LEFT

        dev_text = "  |  ".join(s["dev_timelines"]) if s["dev_timelines"] else ""
        ws.cell(row=row, column=2, value=dev_text).font = DATA_FONT
        ws.cell(row=row, column=2).border = THIN_BORDER
        ws.cell(row=row, column=2).alignment = DATA_ALIGNMENT_LEFT

        ws.cell(row=row, column=3, value=s["test_timeline"]).font = DATA_FONT
        ws.cell(row=row, column=3).border = THIN_BORDER
        ws.cell(row=row, column=3).alignment = DATA_ALIGNMENT

    wb.save(output_path)
    print(f"✅ 排期结果已导出: {output_path}")

