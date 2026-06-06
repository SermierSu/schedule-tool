"""排期工具 — Excel 输入解析与校验（重构版）

改造点：
  1. 删除 MODULES 硬编码校验（允许任意模块名）
  2. 可选 allowed_modules 约束（通过 CLI --allowed-modules 或配置文件）
  3. 研发人员列为空时不再报错，由 schedule.py 后续解析补充
"""

import sys
from datetime import date, datetime
from typing import Optional

from openpyxl import load_workbook

from config import INPUT_COLUMNS
from models import Task


# ── 基础类型解析 ────────────────────────────────────────

def _parse_date(value) -> Optional[date]:
    """解析日期值，支持 datetime, date 和 str 类型"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
        for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                continue
        raise ValueError(f"无法解析日期: {value}")
    raise ValueError(f"不支持的日期类型: {type(value)}")


def _parse_int(value) -> Optional[int]:
    """解析整数值"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        v = int(value)
        if v != value:
            raise ValueError(f"非整数: {value}")
        return v
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
        return int(value)
    return int(value)


# ── 列名校验 ─────────────────────────────────────────────

def _validate_columns(header: list[str]) -> None:
    """校验 Excel 必要列名是否与模板一致（允许额外列）"""
    # 只校验前 len(INPUT_COLUMNS) 列
    check_count = min(len(header), len(INPUT_COLUMNS))
    for i in range(check_count):
        expected = INPUT_COLUMNS[i]
        actual = str(header[i]).strip()
        if actual != expected:
            print(
                f"❌ 第 {i+1} 列列名不匹配：期望「{expected}」，实际「{actual}」",
                file=sys.stderr,
            )
            sys.exit(1)

    if len(header) < len(INPUT_COLUMNS):
        print(
            f"❌ 列数不足：期望至少 {len(INPUT_COLUMNS)} 列，实际 {len(header)} 列",
            file=sys.stderr,
        )
        print(f"   期望列名: {INPUT_COLUMNS}", file=sys.stderr)
        sys.exit(1)


def _get_column_index(header: list[str], col_name: str) -> int:
    """根据列名获取列索引"""
    try:
        return header.index(col_name)
    except ValueError:
        print(f"❌ 未找到列「{col_name}」", file=sys.stderr)
        sys.exit(1)


# ── 首批任务校验 ─────────────────────────────────────────

def _validate_first_batch_tasks(tasks: list[Task]) -> None:
    """验证每个研发的第一个任务是否都填写了研发开始时间（跳过纯测试任务）"""
    first_task_by_dev: dict[str, Task] = {}
    for t in tasks:
        dev = t.developer
        # 跳过纯测试任务（无研发工作量、无研发人员）
        if t.dev_workload == 0 or not dev:
            continue
        if dev not in first_task_by_dev:
            first_task_by_dev[dev] = t

    for dev, task in first_task_by_dev.items():
        if task.dev_start is None:
            print(
                f"❌ 研发「{dev}」的第一个任务「{task.requirement}」未填写研发开始时间",
                file=sys.stderr,
            )
            sys.exit(1)


# ── 主入口 ───────────────────────────────────────────────

def read_input(
    filepath: str,
    allowed_modules: Optional[list[str]] = None,
) -> list[Task]:
    """
    读取并校验输入 Excel 文件，返回 Task 列表

    :param filepath:         Excel 文件路径
    :param allowed_modules:  可选，允许的模块名列表（None=不校验）
    """
    try:
        wb = load_workbook(filepath, data_only=True)
    except FileNotFoundError:
        print(f"❌ 文件不存在: {filepath}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"❌ 无法打开文件: {e}", file=sys.stderr)
        sys.exit(1)

    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))

    if len(rows) < 2:
        print("❌ Excel 文件为空或只有表头", file=sys.stderr)
        sys.exit(1)

    header = [str(c).strip() if c else "" for c in rows[0]]
    _validate_columns(header)

    # 列索引映射
    col_idx: dict[str, int] = {}
    for col_name in INPUT_COLUMNS:
        col_idx[col_name] = _get_column_index(header, col_name)

    errors: list[str] = []
    tasks: list[Task] = []

    for row_num, row in enumerate(rows[1:], start=2):
        # 跳过全空行
        if all(c is None or (isinstance(c, str) and c.strip() == "") for c in row):
            continue

        try:
            requirement = str(row[col_idx["需求/问题名称"]]).strip()
            if not requirement:
                errors.append(f"第 {row_num} 行：需求/问题名称为空")
                continue

            # ── 模块：可选校验 ──
            module = str(row[col_idx["模块"]]).strip()
            if allowed_modules is not None and module not in allowed_modules:
                errors.append(
                    f"第 {row_num} 行：模块「{module}」不在允许范围 {allowed_modules}"
                )
                continue
            # 若 allowed_modules=None，接受任意非空模块名
            if not module:
                errors.append(f"第 {row_num} 行：模块为空")
                continue

            # ── 研发人员：允许为空（None → ""）──
            dev_raw = row[col_idx["研发人员"]]
            developer = str(dev_raw).strip() if dev_raw else ""

            # ── 研发工作量（允许为 0，纯测试场景）──
            workload_raw = row[col_idx["工作量（人日）"]]
            try:
                dev_workload = _parse_int(workload_raw)
            except (ValueError, TypeError) as e:
                errors.append(f"第 {row_num} 行：工作量「{workload_raw}」{e}")
                continue

            if dev_workload is None or dev_workload < 0:
                errors.append(f"第 {row_num} 行：工作量必须为非负整数，实际「{workload_raw}」")
                continue

            # ── 测试工作量（允许为 0 或空，纯研发场景）──
            test_workload_raw = row[col_idx["测试工作量（人日）"]]
            try:
                test_workload = _parse_int(test_workload_raw)
            except (ValueError, TypeError):
                test_workload = 0  # 空值视为无测试

            if test_workload is None:
                test_workload = 0

            # ── 双零拒绝 ──
            if dev_workload == 0 and test_workload == 0:
                errors.append(f"第 {row_num} 行：研发和测试工作量不能同时为 0")
                continue

            # 研发开始时间
            dev_start_raw = row[col_idx["研发开始时间"]]
            try:
                dev_start = _parse_date(dev_start_raw)
            except ValueError as e:
                errors.append(f"第 {row_num} 行：研发开始时间「{dev_start_raw}」{e}")
                continue

            # ── 纯测试任务：研发开始时间必填（作为最早可测试时间）──
            if dev_workload == 0 and test_workload > 0 and dev_start is None:
                errors.append(
                    f"第 {row_num} 行：纯测试任务（工作量=0）"
                    f"必须填写「研发开始时间」作为最早可测试时间"
                )
                continue

            # 优先级（可选）
            priority_raw = row[col_idx["优先级"]]
            try:
                priority = _parse_int(priority_raw) if priority_raw is not None else None
            except (ValueError, TypeError):
                priority = None

            # 版本号（可选）
            version = (
                str(row[col_idx["版本号"]]).strip()
                if row[col_idx["版本号"]]
                else ""
            )

            task = Task(
                version=version,
                requirement=requirement,
                module=module,
                developer=developer,  # 可能为空（纯测试场景）
                dev_workload=dev_workload,
                dev_start=dev_start,
                test_workload=test_workload,
                priority=priority,
                row_index=row_num,
                is_manually_set=dev_start is not None,
            )
            tasks.append(task)

        except IndexError as e:
            errors.append(f"第 {row_num} 行：列数据不完整 ({e})")
        except Exception as e:
            errors.append(f"第 {row_num} 行：解析异常 - {e}")

    if errors:
        print("❌ 输入文件存在以下错误：", file=sys.stderr)
        for err in errors:
            print(f"   {err}", file=sys.stderr)
        sys.exit(1)

    if not tasks:
        print("❌ 没有读取到任何有效数据", file=sys.stderr)
        sys.exit(1)

    # 校验首批需求的研发开始时间（仅校验有研发人员姓名的）
    _validate_first_batch_tasks(tasks)

    return tasks


# ── 研发人员解析（供 schedule.py 调用）────────────────

def resolve_developers(
    tasks: list[Task],
    dev_names: Optional[list[str]],
    num_developers: int,
) -> None:
    """
    三级优先级补充研发人员名称：

    1. Excel 中研发人员列已有值 → 保留（最高优先级）
    2. dev_names 列表给定         → 按列表轮询分配
    3. num_developers > 0         → 生成 Dev1..N，按轮询分配

    直接在 tasks 上修改（in-place）。

    :param tasks:             Task 列表（in-out）
    :param dev_names:         命令行 --dev-names 列表，如 ["Alice","Bob"]
    :param num_developers:    命令行 --developers N（dev_names 为空时生效）
    """
    # 确定要使用的名称列表（优先级：dev_names > num_developers > 不补充）
    name_list: Optional[list[str]] = None
    if dev_names:
        name_list = dev_names
    elif num_developers > 0:
        name_list = [f"Dev {i+1}" for i in range(num_developers)]

    if not name_list:
        # 无补充来源，检查是否有研发工作量的 task 缺 developer
        empty_tasks = [
            t for t in tasks
            if not t.developer and t.dev_workload > 0  # 只检查有研发工作量的
        ]
        if empty_tasks:
            print(
                "❌ 以下任务未指定研发人员，"
                "请在 Excel 中填写或使用 --dev-names / --developers 参数：",
                file=sys.stderr,
            )
            for t in empty_tasks[:5]:
                print(f"   {t.requirement}（{t.module}）", file=sys.stderr)
            sys.exit(1)
        return

    # 轮询分配：只补充有研发工作量且 developer 为空的 task
    idx = 0
    for t in tasks:
        if not t.developer and t.dev_workload > 0:
            t.developer = name_list[idx % len(name_list)]
            idx += 1
