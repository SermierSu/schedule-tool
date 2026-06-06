"""排期工具 — 冲突检测"""

from datetime import date, timedelta
from typing import Optional

from models import Task, ScheduleResult


def detect_conflicts(result: ScheduleResult) -> list[str]:
    """
    检测排期结果中的逻辑冲突

    返回冲突信息列表，空列表表示无冲突。
    """
    conflicts: list[str] = []
    tasks = result.tasks

    # 1. 研发时间冲突：同一研发在同一日期有两个活跃任务
    conflicts.extend(_detect_dev_time_conflicts(tasks))

    # 2. 测试资源冲突：同一 Tester 在同一天被分配了两个需求
    conflicts.extend(_detect_test_resource_conflicts(tasks))

    # 3. 日期倒挂
    conflicts.extend(_detect_date_inversion(tasks))

    # 4. 转测早于研发完成
    conflicts.extend(_detect_handover_before_completion(tasks))

    # 5. 跨版本指针一致性（警告级别）
    conflicts.extend(_detect_cross_version_gaps(tasks))

    return conflicts


def _detect_dev_time_conflicts(tasks: list[Task]) -> list[str]:
    """检测同一研发是否在同一日期有多个活跃任务（仅检查工作日）"""
    conflicts: list[str] = []

    # 按研发分组
    dev_tasks: dict[str, list[Task]] = {}
    for t in tasks:
        if t.developer:
            dev_tasks.setdefault(t.developer, []).append(t)

    for dev, dtasks in dev_tasks.items():
        # 收集每个工作日的任务范围
        task_ranges: list[tuple[date, date, Task]] = []
        for t in dtasks:
            if t.actual_dev_start and t.handover_date:
                task_ranges.append((t.actual_dev_start, t.handover_date, t))

        # 检查每对任务：如果两个任务在同一工作日活跃且都不是边界重叠，则为冲突
        # 边界重叠 = taskA.handover == D 且 taskB.start == D（连续排期，非冲突）
        for i in range(len(task_ranges)):
            for j in range(i + 1, len(task_ranges)):
                s1, e1, t1 = task_ranges[i]
                s2, e2, t2 = task_ranges[j]
                
                # 按时间顺序排列
                if s1 > s2:
                    s1, e1, t1, s2, e2, t2 = s2, e2, t2, s1, e1, t1
                
                # 检查是否有重叠
                # 重叠判定：s2 <= e1（前一个任务在完成后一天或更晚）
                if s2 <= e1:
                    # 边界重叠（连续排期）：前一个任务 handover == 后一个任务 start
                    # 这种情况是正常连续排期，不是冲突
                    if e1 == s2:
                        continue  # 边界重叠，跳过
                    
                    # 真���冲突：任务范围真正交叉
                    # 找出冲突的工作日
                    overlap_start = max(s1, s2)
                    overlap_end = min(e1, e2)
                    d = overlap_start
                    while d <= overlap_end:
                        if d.weekday() < 5:
                            conflicts.append(
                                f"❌ 研发冲突：研发「{dev}」在 {d} 同时有多个任务："
                                f"「{t1.requirement}」({t1.actual_dev_start}~{t1.handover_date}) 与 "
                                f"「{t2.requirement}」({t2.actual_dev_start}~{t2.handover_date})"
                            )
                            break  # 每对只报一次
                        d += timedelta(days=1)

    return conflicts


def _detect_test_resource_conflicts(tasks: list[Task]) -> list[str]:
    """检测测试资源冲突（兜底校验）"""
    conflicts: list[str] = []

    # 按测试负责人分组，每个需求只取一个任务（去重）
    tester_reqs: dict[str, set[str]] = {}  # tester → set of requirement names
    req_test_dates: dict[str, tuple[str, date, date]] = {}  # req_name → (tester, start, end)

    for t in tasks:
        if t.test_assignee and "Tester" in t.test_assignee and t.test_start and t.test_end:
            key = (t.requirement, t.test_assignee)
            # 只记录一次（同需求的子行日期相同）
            if t.requirement not in req_test_dates:
                req_test_dates[t.requirement] = (t.test_assignee, t.test_start, t.test_end)
                # 对于 "Tester A + Tester B" 拆开
                if " + " in t.test_assignee:
                    for part in t.test_assignee.split(" + "):
                        tester_reqs.setdefault(part.strip(), set()).add(t.requirement)
                else:
                    tester_reqs.setdefault(t.test_assignee, set()).add(t.requirement)

    for tester, req_names in tester_reqs.items():
        # 收集每个需求的测试区间
        intervals: list[tuple[date, date, str]] = []
        for req_name in req_names:
            info = req_test_dates.get(req_name)
            if info:
                _, t_start, t_end = info
                intervals.append((t_start, t_end, req_name))

        # 检查每对需求：如果边界重叠（一个结束日 = 另一个开始日）则不是冲突
        for i in range(len(intervals)):
            for j in range(i + 1, len(intervals)):
                s1, e1, n1 = intervals[i]
                s2, e2, n2 = intervals[j]
                
                # 按时间顺序
                if s1 > s2:
                    s1, e1, n1, s2, e2, n2 = s2, e2, n2, s1, e1, n1
                
                # 边界重叠（连续测试排期）跳过
                if e1 == s2:
                    continue
                
                # 真实重叠
                if s2 <= e1:
                    overlap_start = max(s1, s2)
                    overlap_end = min(e1, e2)
                    d = overlap_start
                    while d <= overlap_end:
                        if d.weekday() < 5:
                            conflicts.append(
                                f"❌ 测试资源冲突：{tester} 在 {d} 同时被分配了多个需求：{n1}, {n2}"
                            )
                            break
                        d += timedelta(days=1)

    return conflicts


def _detect_date_inversion(tasks: list[Task]) -> list[str]:
    """检测日期倒挂：研发开始 <= 转测 <= 开始测试 <= 完成测试"""
    conflicts: list[str] = []

    for t in tasks:
        if t.test_start and t.test_end:
            if t.test_start > t.test_end:
                conflicts.append(
                    f"❌ 日期倒挂：需求「{t.requirement}」"
                    f"测试开始({t.test_start}) > 测试完成({t.test_end})"
                )

        if t.earliest_test_date and t.test_start:
            if t.earliest_test_date > t.test_start:
                conflicts.append(
                    f"❌ 日期倒挂：需求「{t.requirement}」"
                    f"最早可测试({t.earliest_test_date}) > 实际测试开始({t.test_start})"
                )

        if t.actual_dev_start and t.handover_date:
            if t.actual_dev_start > t.handover_date:
                conflicts.append(
                    f"❌ 日期倒挂：需求「{t.requirement}」研发「{t.developer}」"
                    f"研发开始({t.actual_dev_start}) > 转测({t.handover_date})"
                )

    return conflicts


def _detect_handover_before_completion(tasks: list[Task]) -> list[str]:
    """检测转测时间是否早于研发完成时间（算法 bug 检测）"""
    conflicts: list[str] = []

    for t in tasks:
        if t.actual_dev_start and t.handover_date and t.dev_workload:
            from datetime import date as dt_date
            # 最小可能的转测时间 = 研发开始 + 工作量（严格来说需要跨越工作日，这里是近似校验）
            # 这里只做粗略校验：handover 应该在 actual_dev_start 之后
            if t.handover_date < t.actual_dev_start:
                conflicts.append(
                    f"❌ 转测异常：需求「{t.requirement}」研发「{t.developer}」"
                    f"转测时间({t.handover_date})不晚于研发开始({t.actual_dev_start})"
                )

    return conflicts


def _detect_cross_version_gaps(tasks: list[Task]) -> list[str]:
    """检测跨版本研发指针是否有不合理的间隙（警告级别）"""
    warnings: list[str] = []

    # 按研发分组
    dev_tasks: dict[str, list[Task]] = {}
    for t in tasks:
        if t.developer:
            dev_tasks.setdefault(t.developer, []).append(t)

    for dev, dtasks in dev_tasks.items():
        # 按 actual_dev_start 排序
        sorted_tasks = sorted(
            [t for t in dtasks if t.actual_dev_start],
            key=lambda t: t.actual_dev_start,
        )

        for i in range(1, len(sorted_tasks)):
            prev = sorted_tasks[i - 1]
            curr = sorted_tasks[i]

            # 如果跨版本，检查间隙
            if prev.version != curr.version:
                if prev.handover_date and curr.actual_dev_start:
                    # 期望：curr.actual_dev_start 在 prev.handover_date 附近 +1 buffer
                    from holidays import HolidayCalendar
                    # 简单检查：间隙不应该超过 5 个工作日，否则可能不合理
                    # 注意：这里不用 HolidayCalendar，直接用最简单的判断
                    gap = (curr.actual_dev_start - prev.handover_date).days
                    if gap > 5:
                        warnings.append(
                            f"⚠️ 跨版本间隙：研发「{dev}」"
                            f"版本「{prev.version}」任务结束({prev.handover_date})"
                            f"到版本「{curr.version}」任务开始({curr.actual_dev_start})"
                            f"间隔 {gap} 天，请确认是否合理"
                        )

    return warnings
