#!/usr/bin/env python3
"""
通用研发排期工具（改造版）

根据 Excel 输入，结合节假日日历和测试资源，
自动计算研发排期和测试排期。
"""

import argparse
import sys

from holidays import create_calendar, BaseCalendar
from input_reader import read_input, resolve_developers
from dev_scheduler import schedule_dev, compute_earliest_test_dates
from test_scheduler import schedule_test, resolve_testers
from conflict_detector import detect_conflicts
from optimizer import optimize, load_constraints
from excel_exporter import export_excel


def parse_args() -> argparse.Namespace:
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description="通用研发排期工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  python schedule.py --input ./排期表.xlsx --saturday 0
  python schedule.py --input ./排期表.xlsx --tester-names "小李,小王"
  python schedule.py --input ./排期表.xlsx --dev-names "Alice,Bob" --developers 3
  python schedule.py --input ./排期表.xlsx --optimize --constraints ./约束.json
        """,
    )

    # ── 输入/输出 ──────────────────────────────────
    parser.add_argument("--input", required=True, help="输入 Excel 文件路径")
    parser.add_argument(
        "--output",
        default="./排期结果.xlsx",
        help="输出 Excel 文件路径（默认: ./排期结果.xlsx）",
    )

    # ── 工作日规则 ──────────────────────────────────
    parser.add_argument(
        "--saturday",
        type=int,
        choices=[0, 1],
        default=0,
        help="周六加班开关：0=周六不工作（默认），1=周六工作（长假内周六除外）",
    )
    parser.add_argument(
        "--no-holidays",
        action="store_true",
        help="忽略所有节假日，纯周历模式（周一~五工作）",
    )
    parser.add_argument(
        "--region",
        type=str,
        default=None,
        help="节假日地区（当前支持 cn=中国，需安装 chinese_calendar）",
    )
    parser.add_argument(
        "--holidays",
        default=None,
        help="自定义节假日 JSON 文件路径（与内置节假日合并）",
    )

    # ── 研发人员（二选一，名字优先）────────────────
    parser.add_argument(
        "--dev-names",
        type=str,
        default=None,
        help="研发人员姓名列表（逗号分隔），Excel 对应列为空时生效",
    )
    parser.add_argument(
        "--developers",
        type=int,
        default=None,
        help="研发人员数量（Excel 列为空时，自动生成 Dev1..N 轮询分配）",
    )

    # ── 测试人员（二选一，名字优先）────────────────
    parser.add_argument(
        "--tester-names",
        type=str,
        default=None,
        help="测试人员姓名列表（逗号分隔），优先级高于 --testers",
    )
    parser.add_argument(
        "--testers",
        type=int,
        default=None,
        help="测试人员数量（默认 2 人）",
    )

    # ── 排期规则 ──────────────────────────────────
    parser.add_argument(
        "--parallel-threshold",
        type=int,
        default=14,
        help="测试并行阈值（人日），>= 此值时多人并行（默认: 14，0=禁用并行）",
    )
    parser.add_argument(
        "--buffer",
        type=int,
        default=1,
        help="研发转测后到下一个任务之间的 buffer 天数（默认: 1）",
    )
    parser.add_argument(
        "--delivery-offset",
        type=int,
        default=None,
        help="交付延迟工作日数（设置后在输出中增加「交付时间」列，0=交付=测试完成日）",
    )

    # ── 优化模式 ──────────────────────────────────
    parser.add_argument(
        "--optimize",
        action="store_true",
        help="启用约束求解模式，自动寻找最优需求排序（需配合 --constraints）",
    )
    parser.add_argument(
        "--constraints",
        default=None,
        help="约束文件路径（JSON 格式），定义每个需求的期望交付日期",
    )

    args = parser.parse_args()

    # 校验参数
    if args.optimize and not args.constraints:
        print("❌ 启用 --optimize 时必须同时指定 --constraints", file=sys.stderr)
        sys.exit(1)

    return args


def _parse_name_list(arg_value: str | None) -> list[str] | None:
    """
    解析逗号分隔的姓名列表（支持中英文逗号）

    :return: 姓名列表，或 None（未指定时）
    """
    if not arg_value:
        return None
    names = [n.strip() for n in arg_value.replace("，", ",").split(",") if n.strip()]
    return names if names else None


def main() -> None:
    """主流程"""
    args = parse_args()

    print("=" * 50)
    print("📅 通用研发排期工具")
    print("=" * 50)

    # ── Step 1: 读取输入 ────────────────────────
    print(f"\n📖 读取输入文件: {args.input}")
    tasks = read_input(args.input)
    print(f"   ✓ 读取到 {len(tasks)} 条记录")

    # ── Step 2: 解析研发人员（三级优先）──────────
    dev_names = _parse_name_list(args.dev_names)
    if dev_names:
        print(f"   研发人员（指定姓名）: {', '.join(dev_names)}")
    elif args.developers:
        print(f"   研发人员（按数量生成）: Dev1..Dev{args.developers}")

    resolve_developers(tasks, dev_names, args.developers or 0)
    dev_actual = list(set(t.developer for t in tasks if t.developer and t.dev_workload > 0))
    print(f"   ✓ 研发人员解析完成，共 {len(dev_actual)} 人: {', '.join(dev_actual)}")

    # ── Step 3: 初始化节假日日历 ─────────────────
    print(f"\n📅 初始化节假日日历 (周六加班: {'是' if args.saturday else '否'})")
    cal: BaseCalendar = create_calendar(
        saturday_mode=bool(args.saturday),
        no_holidays=args.no_holidays,
        region=args.region,
        holiday_file=args.holidays,
    )
    cal_type = type(cal).__name__
    print(f"   ✓ 日历类型: {cal_type}")

    # ── Step 4: 可选 — 约束求解优化排序 ────────
    if args.optimize:
        print(f"\n🔧 约束求解模式已启用")
        constraints = load_constraints(args.constraints)
        print(f"   ✓ 加载约束: {args.constraints}")
        tasks = optimize(tasks, constraints, cal)

    # ── Step 5: 研发排期 ────────────────────────
    print(f"\n👨‍💻 计算研发排期...")
    result = schedule_dev(tasks, cal, dev_buffer_days=args.buffer)
    compute_earliest_test_dates(result)
    print(f"   ✓ 研发排期完成（buffer={args.buffer}天）")

    # ── Step 6: 测试排期 ────────────────────────
    print(f"\n🧪 计算测试排期...")
    tester_names = resolve_testers(args.tester_names, args.testers)
    print(f"   测试人员: {', '.join(tester_names)}")
    print(f"   并行阈值: {args.parallel_threshold} 人日")
    schedule_test(
        result, cal,
        tester_names=tester_names,
        parallel_threshold=args.parallel_threshold,
    )
    print(f"   ✓ 测试排期完成")

    # ── Step 7: 冲突检测 ────────────────────────
    print(f"\n🔍 冲突检测...")
    conflicts = detect_conflicts(result)
    if conflicts:
        print(f"   ❌ 发现 {len(conflicts)} 个冲突:")
        for c in conflicts:
            print(f"      {c}")
        print("\n❌ 排期因冲突终止，请修正后重试")
        sys.exit(1)
    else:
        print(f"   ✓ 无冲突")

    # ── Step 8: 导出 Excel ───────────────────────
    print(f"\n📤 导出排期结果...")
    export_excel(
        result, args.output,
        cal=cal,
        delivery_offset=args.delivery_offset,
    )

    # ── 统计信息 ──────────────────────────────
    dev_count = len(set(t.developer for t in result.tasks if t.developer and t.dev_workload > 0))
    req_count = len(result.get_requirements())
    print(f"\n📊 排期统计:")
    print(f"   • 需求数: {req_count}")
    print(f"   • 研发人数: {dev_count}")
    print(f"   • 总记录数: {len(result.tasks)}")

    all_dates = []
    for t in result.tasks:
        if t.actual_dev_start:
            all_dates.append(t.actual_dev_start)
        if t.test_end:
            all_dates.append(t.test_end)
    if all_dates:
        print(f"   • 排期范围: {min(all_dates)} ~ {max(all_dates)}")

    if args.delivery_offset is not None:
        print(f"   • 交付延迟: {args.delivery_offset} 个工作日")

    print("\n✅ 排期完成!")


if __name__ == "__main__":
    main()
