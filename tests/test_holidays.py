"""测试：节假日日历模块"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from datetime import date
from holidays import HolidayCalendar


def test_default_mode():
    """默认模式：周末不加班"""
    cal = HolidayCalendar(saturday_mode=False)

    # 工作日
    assert cal.is_working_day(date(2026, 5, 11)), "周一应工作"
    assert cal.is_working_day(date(2026, 5, 12)), "周二应工作"
    assert cal.is_working_day(date(2026, 5, 15)), "周五应工作"

    # 周末
    assert not cal.is_working_day(date(2026, 5, 16)), "周六默认不工作"
    assert not cal.is_working_day(date(2026, 5, 10)), "周日永远不工作"

    # 法定节假日（chinese_calendar 数据，五一实际安排为1-5日）
    assert not cal.is_working_day(date(2026, 5, 1)), "五一放假"
    assert not cal.is_working_day(date(2026, 10, 1)), "国庆放假"

    # 调休上班日
    assert cal.is_working_day(date(2026, 2, 14)), "春节调休上班"
    assert cal.is_working_day(date(2026, 5, 9)), "五一调休上班"


def test_saturday_mode():
    """周六加班模式"""
    cal = HolidayCalendar(saturday_mode=True)

    # 普通周六（非假期）应工作
    assert cal.is_working_day(date(2026, 5, 16))

    # 周日仍不工作
    assert not cal.is_working_day(date(2026, 5, 10))

    # 长假内的周六不加班（国庆 10/3 在长假内）
    assert not cal.is_working_day(date(2026, 10, 3))

    # 春节长假末尾的周六（2/21）
    assert not cal.is_working_day(date(2026, 2, 21))


def test_advance_working_days():
    """日期推进"""
    cal = HolidayCalendar(saturday_mode=False)

    # 周一 +5天 = 周五
    result = cal.advance_working_days(date(2026, 5, 11), 5)
    assert result == date(2026, 5, 15)

    # 周五 +3天 = 下周三（跳过周末）
    result = cal.advance_working_days(date(2026, 5, 15), 3)
    assert result == date(2026, 5, 19), f"实际{result}"

    # 五一前 +3天 = 节后（chinese_calendar数据显示五一为5/1-5/5）
    result = cal.advance_working_days(date(2026, 4, 30), 3)
    # 4/30 Thu(1) → 跳过5/1-5/5 → 5/6 Wed(2) → 5/7 Thu(3)
    assert result == date(2026, 5, 7), f"实际{result}"


def test_next_working_day():
    """下一个工作日"""
    cal = HolidayCalendar(saturday_mode=False)

    # 周五的下一个 = 周一
    result = cal.next_working_day(date(2026, 5, 15))
    assert result == date(2026, 5, 18)

    # 4/30的下一个 = 5/6（跳过五一5/1-5/5）
    result = cal.next_working_day(date(2026, 4, 30))
    assert result == date(2026, 5, 6), f"实际{result}"


def test_count_working_days():
    """工作日计数"""
    cal = HolidayCalendar(saturday_mode=False)

    # 周一到周五 = 5天
    result = cal.count_working_days(date(2026, 5, 11), date(2026, 5, 15))
    assert result == 5

    # 周五到下周二 = 3天（跳过周末）
    result = cal.count_working_days(date(2026, 5, 15), date(2026, 5, 19))
    assert result == 3, f"实际{result}"


def test_cross_year():
    """跨年场景：2027年（chinese_calendar 无数据时回退周历）"""
    cal = HolidayCalendar(saturday_mode=False)

    # 2027年普通周一应工作
    assert cal.is_working_day(date(2027, 1, 4)), "2027周一应工作"
    # 2027周末不工作
    assert not cal.is_working_day(date(2027, 1, 2)), "2027周六不工作"
    assert not cal.is_working_day(date(2027, 1, 3)), "2027周日不工作"


def test_cross_year_saturday_mode():
    """跨年 + 周六加班"""
    cal = HolidayCalendar(saturday_mode=True)

    # 2027普通周六应工作
    assert cal.is_working_day(date(2027, 1, 9)), "2027周六加班"
