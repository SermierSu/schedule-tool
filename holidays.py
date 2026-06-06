"""排期工具 — 节假日日历模块（重构版）

支持三种模式：
  1. WeekdayCalendar  ：纯周历，周一~五工作，无节假日
  2. JsonCalendar     ：基于自定义 JSON 文件的节假日
  3. ChineseCalendar  ：中国节假日（依赖可选包 chinese_calendar）

使用 create_calendar(args) 工厂函数根据命令行参数创建对应实例。
chinese_calendar 为可选依赖，未安装时自动回退到周历模式。
"""

import json
import sys
from abc import ABC, abstractmethod
from datetime import date, timedelta
from typing import Optional


# ── 可选依赖：chinese_calendar ───────────────────────────────
try:
    from chinese_calendar import is_workday as _cn_is_workday
    from chinese_calendar import is_holiday as _cn_is_holiday
    _HAS_CN_CALENDAR = True
except ImportError:
    _HAS_CN_CALENDAR = False

    def _cn_is_workday(d: date) -> bool:
        return d.weekday() < 5

    def _cn_is_holiday(d: date) -> bool:
        return d.weekday() >= 5


# ── 抽象基类 ─────────────────────────────────────────────────
class BaseCalendar(ABC):
    """日历抽象基类，定义所有日历必须实现的接口"""

    @abstractmethod
    def is_working_day(self, d: date) -> bool:
        """判断某天是否为工作日"""
        ...

    @abstractmethod
    def advance_working_days(self, start: date, days: int) -> date:
        """
        从 start 开始（包含），推进 days 个工作日，返回完成日期
        例如：start=周一, days=5 → 返回周五
        """
        ...

    @abstractmethod
    def next_working_day(self, start: date) -> date:
        """从 start 的下一天开始，找到第一个工作日"""
        ...

    @abstractmethod
    def count_working_days(self, start: date, end: date) -> int:
        """计算 start 到 end 之间的工作日天数（包含两端）"""
        ...

    # ── 通用工具方法（子类可直接继承）─────────────────

    def format_date(self, d: date) -> str:
        """格式化日期为 MM/DD"""
        return d.strftime("%m/%d")

    def _cn_safe_is_holiday(self, d: date) -> bool:
        """安全调用 chinese_calendar.is_holiday()，年份不支持时按周历"""
        if not _HAS_CN_CALENDAR:
            return d.weekday() >= 5
        try:
            return _cn_is_holiday(d)
        except NotImplementedError:
            return d.weekday() >= 5

    def _cn_safe_is_workday(self, d: date) -> bool:
        """安全调用 chinese_calendar.is_workday()，年份不支持时按周历"""
        if not _HAS_CN_CALENDAR:
            return d.weekday() < 5
        try:
            return _cn_is_workday(d)
        except NotImplementedError:
            return d.weekday() < 5


# ── 模式一：纯周历（无节假日）────────────────────────────
class WeekdayCalendar(BaseCalendar):
    """纯周历模式：周一至周五工作，忽略所有法定节假日"""

    def __init__(self, saturday_mode: bool = False):
        """
        :param saturday_mode: 周六是否加班（True=工作）
        """
        self.saturday_mode = saturday_mode

    def is_working_day(self, d: date) -> bool:
        # 周日永远不工作
        if d.weekday() == 6:
            return False
        # 周六
        if d.weekday() == 5:
            return self.saturday_mode
        # 周一~五
        return True

    def advance_working_days(self, start: date, days: int) -> date:
        current = start
        count = 1 if self.is_working_day(current) else 0
        while count < days:
            current += timedelta(days=1)
            if self.is_working_day(current):
                count += 1
        return current

    def next_working_day(self, start: date) -> date:
        current = start
        while True:
            current += timedelta(days=1)
            if self.is_working_day(current):
                return current

    def count_working_days(self, start: date, end: date) -> int:
        count = 0
        current = start
        while current <= end:
            if self.is_working_day(current):
                count += 1
            current += timedelta(days=1)
        return count


# ── 模式二：自定义 JSON 节假日 ────────────────────────────
class JsonCalendar(WeekdayCalendar):
    """
    基于 JSON 文件的自定义节假日日历

    JSON 格式：
    {
      "holidays": ["2026-01-01", "2026-12-25"],
      "extra_workdays": ["2026-02-14"]
    }
    holidays      : 法定节假日（不工作）
    extra_workdays: 调休上班日（工作）
    """

    def __init__(
        self,
        saturday_mode: bool = False,
        holiday_file: Optional[str] = None,
    ):
        super().__init__(saturday_mode=saturday_mode)
        self._custom_holidays: set[date] = set()
        self._custom_workdays: set[date] = set()

        if holiday_file:
            self._merge_custom_holidays(holiday_file)

    def _merge_custom_holidays(self, filepath: str) -> None:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        for d_str in data.get("holidays", []):
            self._custom_holidays.add(date.fromisoformat(d_str))
        for d_str in data.get("extra_workdays", []):
            self._custom_workdays.add(date.fromisoformat(d_str))

    def is_working_day(self, d: date) -> bool:
        # 1. 用户自定义覆盖（最高优先级）
        if d in self._custom_holidays:
            return False
        if d in self._custom_workdays:
            return True
        # 2. 周日永远不工作
        if d.weekday() == 6:
            return False
        # 3. 周六加班模式
        if d.weekday() == 5 and self.saturday_mode:
            return True
        # 4. 周一~五
        if d.weekday() < 5:
            return True
        return False


# ── 模式三：中国节假日（依赖 chinese_calendar）────────────
class ChineseCalendar(JsonCalendar):
    """
    中国节假日日历（依赖可选包 chinese_calendar）

    在 JsonCalendar 的基础上，用 chinese_calendar 判定工作日。
    若 chinese_calendar 未安装，自动退化为 JsonCalendar（纯 JSON + 周历）。
    """

    def __init__(
        self,
        saturday_mode: bool = False,
        holiday_file: Optional[str] = None,
    ):
        super().__init__(
            saturday_mode=saturday_mode,
            holiday_file=holiday_file,
        )
        # 标记 chinese_calendar 是否可用
        self._cn_available = _HAS_CN_CALENDAR

    def _is_in_long_holiday(self, d: date) -> bool:
        """判断某天是否处于 3 天以上的连续假期中（用于周六加班模式）"""
        if not self._cn_available:
            return False
        try:
            is_hol = _cn_is_holiday(d)
            if not is_hol:
                return False
        except NotImplementedError:
            return False

        # 向前扫描
        count = 0
        cur = d
        while True:
            try:
                if not _cn_is_holiday(cur):
                    break
            except NotImplementedError:
                break
            count += 1
            cur += timedelta(days=1)
        # 向后扫描
        cur = d - timedelta(days=1)
        while True:
            try:
                if not _cn_is_holiday(cur):
                    break
            except NotImplementedError:
                break
            count += 1
            cur -= timedelta(days=1)

        return count >= 3

    def is_working_day(self, d: date) -> bool:
        # 1. 用户自定义覆盖（最高优先级）
        if d in self._custom_holidays:
            return False
        if d in self._custom_workdays:
            return True

        # 2. 周日永远不工作
        if d.weekday() == 6:
            return False

        # 3. 周六加班模式（长假内的周六除外）
        if d.weekday() == 5 and self.saturday_mode:
            if self._is_in_long_holiday(d):
                return False
            return True

        # 4. chinese_calendar 判定（含调休）
        if self._cn_available:
            return self._cn_safe_is_workday(d)

        # 5. 回退：周历
        return d.weekday() < 5


# ── 工厂函数 ───────────────────────────────────────────────
def create_calendar(
    saturday_mode: bool = False,
    no_holidays: bool = False,
    region: Optional[str] = None,
    holiday_file: Optional[str] = None,
) -> BaseCalendar:
    """
    根据参数创建合适的日历实例

    :param saturday_mode: 周六是否加班
    :param no_holidays:   是否忽略所有节假日（纯周历）
    :param region:         节假日地区（目前仅支持 "cn"）
    :param holiday_file:   自定义节假日 JSON 文件路径
    :return: BaseCalendar 实例
    """
    # 优先级：no_holidays > region/cn > holiday_file > 默认(中国)

    if no_holidays:
        return WeekdayCalendar(saturday_mode=saturday_mode)

    if region == "cn" or (not holiday_file and not no_holidays):
        # 尝试中国日历；若 chinese_calendar 未安装则回退
        cal = ChineseCalendar(
            saturday_mode=saturday_mode,
            holiday_file=holiday_file,
        )
        # 如果 chinese_calendar 不可用且没有自定义文件，退化为纯周历
        if not cal._cn_available and not holiday_file:
            print(
                "⚠️  chinese_calendar 未安装，已回退到纯周历模式（周一~五工作）\n"
                "   安装方式：pip install chinese_calendar",
                file=sys.stderr,
            )
            return WeekdayCalendar(saturday_mode=saturday_mode)
        return cal

    if holiday_file:
        return JsonCalendar(
            saturday_mode=saturday_mode,
            holiday_file=holiday_file,
        )

    # 默认：纯周历
    return WeekdayCalendar(saturday_mode=saturday_mode)


# ── 向后兼容：保留原类名 ─────────────────────────────────
# 原有代码 `from holidays import HolidayCalendar` 仍然可用，
# 默认走中国节假日模式（与改造前行为一致）。
def HolidayCalendar(
    saturday_mode: bool = False,
    holiday_file: Optional[str] = None,
):
    """向后兼容的快捷构造函数（改造前默认行为）"""
    return ChineseCalendar(
        saturday_mode=saturday_mode,
        holiday_file=holiday_file,
    )
