"""排期工具 — 数据模型"""

from dataclasses import dataclass, field
from datetime import date
from typing import Optional


@dataclass
class Task:
    """一个研发在一个需求上的工作记录"""

    # === 输入字段 ===
    version: str = ""
    requirement: str = ""
    module: str = ""
    developer: str = ""
    dev_workload: int = 0
    dev_start: Optional[date] = None  # 用户手动填写的开始时间（首批必填）
    test_workload: Optional[int] = None  # 该需求的测试工作量（同需求子行相同）
    priority: Optional[int] = None  # 优先级（用于排序）

    # === 计算结果字段 ===
    actual_dev_start: Optional[date] = None  # 实际研发开始时间（可能被自动调整）
    handover_date: Optional[date] = None  # 该模块的转测时间
    earliest_test_date: Optional[date] = None  # 该需求最早可测试时间（所有模块转测后）
    test_start: Optional[date] = None  # 开始测试时间
    test_end: Optional[date] = None  # 完成测试时间
    test_assignee: Optional[str] = None  # 测试负责人
    test_internal_split: Optional[str] = None  # 仅>=14人日时显示，如 "A:7人日, B:7人日"
    test_actual_duration: Optional[int] = None  # 测试实际工作日天数

    # 原始行号（用于稳定排序，同优先级的 tasks 按此顺序）
    row_index: int = 0

    # 标记是否为手动填写的开始时间（用于冲突检测输出友好信息）
    is_manually_set: bool = False


@dataclass
class ScheduleResult:
    """完整的排期结果"""

    tasks: list[Task] = field(default_factory=list)

    def get_requirements(self) -> list[str]:
        """获取所有需求名称列表（按出现顺序去重）"""
        seen: set[str] = set()
        result: list[str] = []
        for t in self.tasks:
            if t.requirement and t.requirement not in seen:
                seen.add(t.requirement)
                result.append(t.requirement)
        return result

    def get_tasks_by_requirement(self, req: str) -> list[Task]:
        """获取某个需求的所有 task"""
        return [t for t in self.tasks if t.requirement == req]

    def get_tasks_by_developer(self, dev: str) -> list[Task]:
        """获取某个研发的所有 task"""
        return [t for t in self.tasks if t.developer == dev]
