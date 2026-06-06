"""测试：研发排期引擎"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from datetime import date
from models import Task
from dev_scheduler import schedule_dev, compute_earliest_test_dates
from holidays import HolidayCalendar


def test_simple_sequential():
    """简单连续排期：一个研发连续多个任务"""
    cal = HolidayCalendar(saturday_mode=False)
    tasks = [
        Task(requirement="A", module="DNS", developer="张三",
             dev_workload=3, dev_start=date(2026, 5, 11), row_index=1),
        Task(requirement="B", module="DNS", developer="张三",
             dev_workload=2, row_index=2),
        Task(requirement="C", module="DNS", developer="张三",
             dev_workload=4, row_index=3),
    ]

    result = schedule_dev(tasks, cal)

    t = result.tasks
    assert t[0].actual_dev_start == date(2026, 5, 11)
    assert t[0].handover_date == date(2026, 5, 13)  # 5/11 Mon - 5/13 Wed

    assert t[1].actual_dev_start == date(2026, 5, 14)  # next_working_day(5/13)=5/14
    assert t[1].handover_date == date(2026, 5, 15)  # 5/14 Thu - 5/15 Fri

    assert t[2].actual_dev_start == date(2026, 5, 18)  # next_working_day(5/15)=5/18
    assert t[2].handover_date == date(2026, 5, 21)  # 5/18 Mon - 5/21 Thu


def test_multiple_developers():
    """多个研发独立排期"""
    cal = HolidayCalendar(saturday_mode=False)
    tasks = [
        Task(requirement="A", module="DNS", developer="张三",
             dev_workload=5, dev_start=date(2026, 5, 11), row_index=1),
        Task(requirement="A", module="Maple", developer="李四",
             dev_workload=3, dev_start=date(2026, 5, 11), row_index=2),
    ]

    result = schedule_dev(tasks, cal)

    zs = result.tasks[0]
    ls = result.tasks[1]

    assert zs.handover_date == date(2026, 5, 15)  # 5/11-5/15, 5天
    assert ls.handover_date == date(2026, 5, 13)  # 5/11-5/13, 3天


def test_version_priority_ordering():
    """版本号和优先级排序"""
    cal = HolidayCalendar(saturday_mode=False)
    # 故意按反序添加
    tasks = [
        Task(requirement="B", module="DNS", developer="张三",
             dev_workload=2, dev_start=date(2026, 5, 18), priority=2, row_index=2, version="V2.5"),
        Task(requirement="A", module="DNS", developer="张三",
             dev_workload=2, dev_start=date(2026, 5, 11), priority=1, row_index=1, version="V2.5"),
    ]

    result = schedule_dev(tasks, cal)
    # 排序后：A(priority=1) 应在 B(priority=2) 之前
    assert result.tasks[0].requirement == "A"
    assert result.tasks[1].requirement == "B"


def test_earliest_test_date():
    """最早可测试时间计算"""
    cal = HolidayCalendar(saturday_mode=False)
    tasks = [
        Task(requirement="A", module="DNS", developer="张三",
             dev_workload=5, dev_start=date(2026, 5, 11), row_index=1),
        Task(requirement="A", module="前端", developer="王五",
             dev_workload=3, dev_start=date(2026, 5, 11), row_index=2),
    ]

    result = schedule_dev(tasks, cal)
    compute_earliest_test_dates(result)

    # DNS 5/15转测, 前端 5/13转测, 所以最早可测试=max(5/15, 5/13)=5/15
    for t in result.tasks:
        assert t.earliest_test_date == date(2026, 5, 15)
