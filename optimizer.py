"""排期工具 — 约束求解模式"""

import json
import sys
from copy import deepcopy
from datetime import date
from typing import Optional

from holidays import HolidayCalendar
from models import Task, ScheduleResult
from dev_scheduler import schedule_dev, compute_earliest_test_dates
from test_scheduler import schedule_test


def load_constraints(filepath: str) -> dict:
    """加载约束文件"""
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def _evaluate_schedule(
    tasks: list[Task],
    hard_constraints: dict,
    soft_constraints: dict,
) -> tuple[int, int]:
    """
    评估排期结果的约束满足度

    返回 (hard_score, soft_score)
    - hard_score: 硬约束满足数（越高越好）
    - soft_score: 软约束接近度（越高越好）
    """
    # 按需求名称分组
    req_map: dict[str, list[Task]] = {}
    for t in tasks:
        req_map.setdefault(t.requirement, []).append(t)

    hard_met = 0
    hard_total = len(hard_constraints)
    soft_score = 0
    soft_total = len(soft_constraints)

    for req_name, constraint in hard_constraints.items():
        req_tasks = req_map.get(req_name, [])
        if not req_tasks:
            continue

        # 取该需求的测试完成时间
        test_end = None
        for t in req_tasks:
            if t.test_end:
                test_end = t.test_end
                break

        handover_date = None
        for t in req_tasks:
            if t.handover_date:
                handover_date = t.handover_date
                break

        satisfied = True

        if "完成测试时间" in constraint:
            limit = constraint["完成测试时间"]
            if "before" in limit:
                deadline = date.fromisoformat(limit["before"])
                if test_end is None or test_end > deadline:
                    satisfied = False

        if "转测时间" in constraint:
            limit = constraint["转测时间"]
            if "before" in limit:
                deadline = date.fromisoformat(limit["before"])
                if handover_date is None or handover_date > deadline:
                    satisfied = False

        if satisfied:
            hard_met += 1

    for req_name, constraint in soft_constraints.items():
        req_tasks = req_map.get(req_name, [])
        if not req_tasks:
            continue

        test_end = None
        for t in req_tasks:
            if t.test_end:
                test_end = t.test_end
                break

        if test_end and "完成测试时间" in constraint:
            limit = constraint["完成测试时间"]
            if "prefer_before" in limit:
                deadline = date.fromisoformat(limit["prefer_before"])
                # 越接近 deadline 分数越高，超期扣分
                days_surplus = (deadline - test_end).days
                if days_surplus >= 0:
                    soft_score += max(10 - days_surplus, 1)  # 越早分数越低
                else:
                    soft_score += max(-5 * days_surplus, -50)  # 超期扣分

    # 硬约束满足比例作为主要指标，软约束作为次要指标
    if hard_total > 0:
        hard_score = hard_met / hard_total
    else:
        hard_score = 1.0

    return hard_score, soft_score


def optimize(
    tasks: list[Task],
    constraints: dict,
    cal: HolidayCalendar,
) -> list[Task]:
    """
    约束求解：贪心算法寻找最优的需求排序

    每次从未排序列表中选择一个需求追加到当前排序，
    运行完整排期引擎评估评分，选评分最高的。

    返回优化后的排序（Task 列表）。
    """
    hard_constraints = constraints.get("硬约束", {})
    soft_constraints = constraints.get("软约束", {})

    # 按需求名称分组
    req_groups: dict[str, list[Task]] = {}
    for t in tasks:
        req_groups.setdefault(t.requirement, []).append(t)

    req_names = list(req_groups.keys())
    sorted_reqs: list[str] = []
    remaining_reqs = list(req_names)

    print("🔍 正在搜索最优排序...")

    iteration = 0
    while remaining_reqs:
        iteration += 1
        best_req = None
        best_score = (-1.0, -999999)  # (hard_score, soft_score)

        for candidate in remaining_reqs:
            # 尝试将候选需求追加到当前排序
            trial_reqs = sorted_reqs + [candidate]
            trial_tasks: list[Task] = []
            for rn in trial_reqs:
                for tt in req_groups[rn]:
                    trial_tasks.append(deepcopy(tt))

            # 确保每个研发的第一个任务有开始时间
            # （从原始 tasks 中继承）

            # 运行完整排期引擎
            try:
                schedule_result = schedule_dev(trial_tasks, cal)
                compute_earliest_test_dates(schedule_result)
                schedule_test(schedule_result, cal)
            except SystemExit:
                # 排期失败（如缺开始时间），跳过
                continue

            # 评估评分
            hard_score, soft_score = _evaluate_schedule(
                schedule_result.tasks,
                hard_constraints,
                soft_constraints,
            )

            if (hard_score, soft_score) > best_score:
                best_score = (hard_score, soft_score)
                best_req = candidate

        if best_req is None:
            # 所有候选都无法排期，直接取第一个
            best_req = remaining_reqs[0]
            print(f"  ⚠️ 第 {iteration} 轮：无法找到可排期方案，取默认顺序")

        sorted_reqs.append(best_req)
        remaining_reqs.remove(best_req)

        hard_pct = best_score[0] * 100
        print(f"  ✓ 第 {iteration} 轮：选择「{best_req}」，硬约束满足率 {hard_pct:.0f}%")

    # 按优化后顺序构建任务列表
    final_tasks: list[Task] = []
    for rn in sorted_reqs:
        for t in req_groups[rn]:
            final_tasks.append(deepcopy(t))

    # 恢复部分原始字段（dev_start, test_workload 等）
    original_map = {}
    for t in tasks:
        key = (t.requirement, t.module, t.developer)
        original_map[key] = t

    for t in final_tasks:
        key = (t.requirement, t.module, t.developer)
        orig = original_map.get(key)
        if orig:
            t.dev_start = orig.dev_start
            t.test_workload = orig.test_workload
            t.priority = orig.priority
            t.is_manually_set = orig.is_manually_set
            t.row_index = orig.row_index

    print(f"✅ 约束求解完成，共 {iteration} 轮迭代")
    return final_tasks
