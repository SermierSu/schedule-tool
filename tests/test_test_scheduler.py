"""测试：测试排期引擎"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from datetime import date
from models import Task, ScheduleResult
from dev_scheduler import compute_earliest_test_dates
from test_scheduler import schedule_test
from holidays import HolidayCalendar


def _make_result(tasks: list) -> ScheduleResult:
    """辅助：构建 ScheduleResult，手工设置必要字段"""
    # 先计算 earliest_test_date
    for t in tasks:
        if not t.earliest_test_date:
            dates = [tt.handover_date for tt in tasks if tt.requirement == t.requirement and tt.handover_date]
            if dates:
                t.earliest_test_date = max(dates)
    result = ScheduleResult(tasks=tasks)
    compute_earliest_test_dates(result)
    return result


def test_single_tester_small_workload():
    """小于14人日：单人测试"""
    cal = HolidayCalendar(saturday_mode=False)
    tasks = [
        Task(requirement="A", module="DNS", developer="张三",
             dev_workload=3, dev_start=date(2026, 5, 11),
             actual_dev_start=date(2026, 5, 11), handover_date=date(2026, 5, 13),
             test_workload=3, row_index=1),
        Task(requirement="A", module="Maple", developer="李四",
             dev_workload=2, dev_start=date(2026, 5, 11),
             actual_dev_start=date(2026, 5, 11), handover_date=date(2026, 5, 12),
             test_workload=3, row_index=2),
    ]

    result = _make_result(tasks)
    schedule_test(result, cal)

    for t in result.tasks:
        assert t.test_assignee in ("Tester A", "Tester B")
        assert t.test_start is not None
        assert t.test_end is not None
        # 最早可测试 = max(5/13, 5/12) = 5/13
        assert t.test_start == date(2026, 5, 13)
        # 3天测试: 5/13 Wed - 5/15 Fri
        assert t.test_end == date(2026, 5, 15)


def test_parallel_dual_tester():
    """>=14人日：双人并行测试"""
    cal = HolidayCalendar(saturday_mode=False)
    tasks = [
        Task(requirement="BigReq", module="DNS", developer="张三",
             dev_workload=5, dev_start=date(2026, 5, 11),
             actual_dev_start=date(2026, 5, 11), handover_date=date(2026, 5, 15),
             test_workload=14, row_index=1),
        Task(requirement="BigReq", module="前端", developer="王五",
             dev_workload=3, dev_start=date(2026, 5, 11),
             actual_dev_start=date(2026, 5, 11), handover_date=date(2026, 5, 13),
             test_workload=14, row_index=2),
    ]

    result = _make_result(tasks)
    schedule_test(result, cal)

    for t in result.tasks:
        assert t.test_assignee == "Tester A + Tester B"
        # 最早可测试 = max(5/15, 5/13) = 5/15
        assert t.test_start == date(2026, 5, 15)
        # 每人 ceil(14/2)=7天
        # 5/15 Fri(1) → 5/18(2) 5/19(3)...5/25(7)
        assert t.test_end == date(2026, 5, 25), f"实际 {t.test_end}"
        assert t.test_internal_split == "A:7人日, B:7人日"


def test_tester_queue_order():
    """测试队列顺序：两个小需求依次调度"""
    cal = HolidayCalendar(saturday_mode=False)
    tasks = [
        # 需求A: 最早可测试 5/13, 测试 3天
        Task(requirement="A", module="DNS", developer="张三",
             dev_workload=2, dev_start=date(2026, 5, 11),
             actual_dev_start=date(2026, 5, 11), handover_date=date(2026, 5, 12),
             test_workload=3, row_index=1),
        # 需求B: 最早可测试 5/15, 测试 2天
        Task(requirement="B", module="DNS", developer="李四",
             dev_workload=4, dev_start=date(2026, 5, 11),
             actual_dev_start=date(2026, 5, 11), handover_date=date(2026, 5, 14),
             test_workload=2, row_index=2),
    ]
    tasks[0].earliest_test_date = date(2026, 5, 12)  # handover=5/12
    tasks[1].earliest_test_date = date(2026, 5, 14)  # handover=5/14

    result = ScheduleResult(tasks=tasks)

    schedule_test(result, cal)

    # 需求A: Tester A, 5/12-5/14 (3人日)
    a_tasks = [t for t in result.tasks if t.requirement == "A"]
    b_tasks = [t for t in result.tasks if t.requirement == "B"]

    assert a_tasks[0].test_start == date(2026, 5, 12)
    assert a_tasks[0].test_end == date(2026, 5, 14)

    # 需求B: Tester B (A 已忙到5/14，B 空闲), 5/14-5/15 (2人日)
    assert b_tasks[0].test_start == date(2026, 5, 14)
    assert b_tasks[0].test_end == date(2026, 5, 15)


def test_parallel_then_single():
    """大需求用双人后，后续小需求用单人"""
    cal = HolidayCalendar(saturday_mode=False)
    tasks = [
        Task(requirement="Big", module="DNS", developer="张三",
             dev_workload=5, dev_start=date(2026, 5, 11),
             actual_dev_start=date(2026, 5, 11), handover_date=date(2026, 5, 15),
             test_workload=14, row_index=1),
        Task(requirement="Small", module="DNS", developer="李四",
             dev_workload=2, dev_start=date(2026, 5, 18),
             actual_dev_start=date(2026, 5, 18), handover_date=date(2026, 5, 19),
             test_workload=3, row_index=2),
    ]
    tasks[0].earliest_test_date = date(2026, 5, 15)
    tasks[1].earliest_test_date = date(2026, 5, 19)

    result = _make_result(tasks)
    schedule_test(result, cal)

    big = [t for t in result.tasks if t.requirement == "Big"][0]
    small = [t for t in result.tasks if t.requirement == "Small"][0]

    assert big.test_assignee == "Tester A + Tester B"
    # 双人并行结束后(5/26)，Tester A 和 B 都空闲
    # Small 最早可测试 5/19, 但 A 和 B 都忙到 5/26
    # 所以 Small 从 5/26 开始
    assert small.test_assignee in ("Tester A", "Tester B")
    assert small.test_start >= big.test_end  # 应该在 Big 之后


def test_zero_workload_skip():
    """测试工作量为0的需求直接跳过"""
    cal = HolidayCalendar(saturday_mode=False)
    tasks = [
        Task(requirement="NoTest", module="DNS", developer="张三",
             dev_workload=3, dev_start=date(2026, 5, 11),
             actual_dev_start=date(2026, 5, 11), handover_date=date(2026, 5, 13),
             test_workload=0, row_index=1),
    ]
    tasks[0].earliest_test_date = date(2026, 5, 13)

    result = ScheduleResult(tasks=tasks)
    schedule_test(result, cal)

    for t in result.tasks:
        assert t.test_start is None, "测试工作量为0时不应有 test_start"
        assert t.test_end is None, "测试工作量为0时不应有 test_end"
        assert t.test_assignee is None or t.test_assignee == "", "不应分配测试人员"
