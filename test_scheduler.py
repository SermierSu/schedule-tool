"""排期工具 — 测试排期引擎（重构版）

支持动态测试人员列表（名称或数量二选一）：
  --tester-names "Alice,Bob"  →  按指定姓名排期（优先）
  --testers N                    →  按数量自动命名 Tester 1..N

并行规则：
  - 测试工作量 >= parallel_threshold 且 测试人员 >= 2  →  双人（多人）并行
  - 否则 →  单人，最早空闲者接单
"""

import math
from datetime import date, timedelta
from typing import Optional

from holidays import BaseCalendar
from models import Task, ScheduleResult


def resolve_testers(
    tester_names_arg: Optional[str],
    testers_arg: Optional[int],
) -> list[str]:
    """
    解析测试人员列表（名称优先于数量）

    :param tester_names_arg: 命令行 --tester-names "A,B,C"
    :param testers_arg:      命令行 --testers N
    :return: 有序测试人员名称列表
    """
    # 1. --tester-names 优先
    if tester_names_arg:
        names = [
            n.strip() for n in tester_names_arg.replace("，", ",").split(",")
            if n.strip()
        ]
        if names:
            return names
        raise ValueError("--tester-names 未包含有效名称")

    # 2. --testers N
    if testers_arg is not None:
        if testers_arg < 1:
            raise ValueError("--testers 必须为正整数")
        return [f"Tester {i + 1}" for i in range(testers_arg)]

    # 3. 默认：2 人
    return ["Tester 1", "Tester 2"]


def _aggregate_requirements(result: ScheduleResult) -> list[dict]:
    """按需求聚合，返回按最早可测试时间排序的需求列表"""
    req_map: dict[str, dict] = {}

    for task in result.tasks:
        if task.requirement not in req_map:
            req_map[task.requirement] = {
                "name": task.requirement,
                "earliest_test": task.earliest_test_date,
                "test_workload": 0,  # 初始为 0，取第一个非零值
                "tasks": [],
            }

        entry = req_map[task.requirement]
        entry["tasks"].append(task)

        # 取该需求下第一个非零 test_workload（纯研发行 test_workload=0 不覆盖）
        if task.test_workload and task.test_workload > 0:
            if entry["test_workload"] == 0:
                entry["test_workload"] = task.test_workload

    reqs = list(req_map.values())

    # 按最早可测试时间排序（None 排最后）
    reqs.sort(
        key=lambda r: r["earliest_test"]
        if r["earliest_test"]
        else date(9999, 12, 31)
    )

    return reqs


def schedule_test(
    result: ScheduleResult,
    cal: BaseCalendar,
    tester_names: list[str],
    parallel_threshold: int = 14,
) -> None:
    """
    执行测试排期计算

    :param result:             排期结果（含已排好研发时间的 tasks）
    :param cal:                日历实例
    :param tester_names:       测试人员名称列表（有序）
    :param parallel_threshold:  并行阈值（人日），>= 此值时多人并行
    """
    reqs = _aggregate_requirements(result)
    num_testers = len(tester_names)

    # 初始化每人空闲时间
    tester_available: list[date] = [date(1, 1, 1)] * num_testers

    for req in reqs:
        earliest_test = req["earliest_test"]
        workload = req["test_workload"]

        if earliest_test is None or workload is None or workload == 0:
            # 无法排期或无测试工作量
            for task in req["tasks"]:
                task.test_start = None
                task.test_end = None
                task.test_assignee = ""
                task.test_internal_split = ""
                task.test_actual_duration = None
            continue

        # ── 并行判断：工作量 >= 阈值 且 有多人 ──
        if workload >= parallel_threshold and num_testers >= 2:
            # 多人并行：同时开始，平分工作量
            actual_start = max(earliest_test, max(tester_available))
            each_load = math.ceil(workload / num_testers)
            test_end = cal.advance_working_days(actual_start, each_load)

            # 所有人空闲时间都推进到 test_end
            tester_available = [test_end] * num_testers

            assignee = " + ".join(tester_names)
            split_info = ", ".join(
                f"{name}:{each_load}d" for name in tester_names
            )

        else:
            # 单人：最早空闲的 tester 接单
            earliest_idx = tester_available.index(min(tester_available))
            actual_start = max(tester_available[earliest_idx], earliest_test)
            test_end = cal.advance_working_days(actual_start, workload)
            tester_available[earliest_idx] = test_end

            assignee = tester_names[earliest_idx]
            split_info = ""
            actual_duration = cal.count_working_days(actual_start, test_end)

        # 写回所有子 task
        for task in req["tasks"]:
            task.test_start = actual_start
            task.test_end = test_end
            task.test_assignee = assignee
            task.test_internal_split = split_info
            task.test_actual_duration = cal.count_working_days(
                actual_start, test_end
            )


def apply_delivery_offset(
    result: ScheduleResult,
    cal: BaseCalendar,
    delivery_offset: Optional[int],
) -> None:
    """
    若指定了 --delivery-offset N，计算每个需求的交付时间

    交付时间 = 完成测试时间 + N 个工作日
    结果写入 task.delivery_date（需要在 models.py 中保留该字段）

    注意：根据最新设计，delivery_date 已从 Task 中删除。
    如需交付时间，可通过 --delivery-offset 在导出阶段处理，
    或在 Task 中重新加回 delivery_date 字段。

    本函数保留接口，实际交付逻辑由 excel_exporter 在导出时处理。
    """
    # 当前 delivery_date 已从 Task 模型中删除，
    # 交付时间如需输出，将在 excel_exporter 中作为计算列处理。
    pass
