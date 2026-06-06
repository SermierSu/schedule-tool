"""排期工具 — 研发排期引擎"""

import sys
from datetime import date
from typing import Optional

from holidays import HolidayCalendar
from models import Task, ScheduleResult


def _build_version_order(tasks: list[Task]) -> dict[str, int]:
    """按版本在表格中首次出现的行号确定版本优先级（行号越小越优先）"""
    order: dict[str, int] = {}
    for t in tasks:
        if t.version and t.version not in order:
            order[t.version] = t.row_index
    return order


def schedule_dev(
    tasks: list[Task],
    cal: HolidayCalendar,
    dev_buffer_days: int = 1,
) -> ScheduleResult:
    """
    执行研发排期计算

    1. 按研发分组，每个研发维护独立的调度指针
    2. 排序规则：version（按表格首次出现顺序）→ priority → row_index
    3. 遍历所有 task，计算研发开始时间和转测时间
    """
    # 构建版本顺序（按首次出现行号）
    version_order = _build_version_order(tasks)

    # 排序键：版本首次行号 → 优先级 → 子行行号
    def _sort_key(task: Task) -> tuple:
        v = version_order.get(task.version, 999999) if task.version else 999999
        p = task.priority if task.priority is not None else 999999
        return (v, p, task.row_index)

    # 深拷贝避免修改原始对象
    result = ScheduleResult()
    for t in tasks:
        from copy import copy
        result.tasks.append(copy(t))

    # 排序
    result.tasks.sort(key=_sort_key)

    # 每个研发的调度指针
    dev_pointer: dict[str, Optional[date]] = {}

    for task in result.tasks:
        dev = task.developer

        # ── 纯测试任务：跳过研发排期，研发开始时间 = 最早可测试时间 ──
        if task.dev_workload == 0:
            task.actual_dev_start = task.dev_start
            task.handover_date = task.dev_start
            continue

        if task.dev_start is not None:
            # 手动填写了研发开始时间
            start = task.dev_start
            if not cal.is_working_day(start):
                adjusted = cal.next_working_day(start)
                print(
                    f"⚠️ 警告：需求「{task.requirement}」，研发「{dev}」"
                    f"填写的开始时间 {start} 是非工作日，已自动调整到 {adjusted}"
                )
                start = adjusted
            task.actual_dev_start = start
            dev_pointer[dev] = start

        else:
            # 自动推算：调度指针就是下一个任务的开始时间
            ptr = dev_pointer.get(dev)
            if ptr is None:
                print(
                    f"❌ 研发「{dev}」的第一个任务「{task.requirement}」未填写研发开始时间",
                    file=sys.stderr,
                )
                sys.exit(1)
            start = ptr  # 指针已经指向下一个可用工作日
            task.actual_dev_start = start

        # 计算转测时间
        handover = cal.advance_working_days(task.actual_dev_start, task.dev_workload)
        task.handover_date = handover

        # 更新调度指针（转测后 + buffer 天 → 下一个工作日）
        ptr_after_buffer = cal.next_working_day(handover)
        # 跳过 buffer 天
        for _ in range(dev_buffer_days - 1):
            ptr_after_buffer = cal.next_working_day(ptr_after_buffer)
        dev_pointer[dev] = ptr_after_buffer

    return result


def compute_earliest_test_dates(result: ScheduleResult) -> None:
    """
    按需求分组，计算每个需求的最早可测试时间
    （所有模块都转测后 → max of handover_dates）
    """
    # 按需求名称分组
    req_tasks: dict[str, list[Task]] = {}
    for task in result.tasks:
        req_tasks.setdefault(task.requirement, []).append(task)

    for req_name, tlist in req_tasks.items():
        # 最早可测试时间 = 所有模块转测时间中最晚的那个
        handover_dates = [t.handover_date for t in tlist if t.handover_date is not None]
        if handover_dates:
            earliest = max(handover_dates)
            for task in tlist:
                task.earliest_test_date = earliest
