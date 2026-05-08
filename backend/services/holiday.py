"""
中国法定节假日配置
用于计算每月应出勤工作日数
"""
from datetime import date, timedelta
from typing import Set, List, Tuple

# 年节假日配置（每年固定）
ANNUAL_HOLIDAYS: Set[date] = set()

# 年节调休上班日配置（需要周末上班）
ADJUSTED_WORKDAYS: Set[date] = set()


def is_holiday(d: date) -> bool:
    """判断是否为节假日（休息日或法定假日）"""
    if d in ANNUAL_HOLIDAYS:
        return True
    # 检查是否是周末（周六=5，周日=6）
    if d.weekday() in (5, 6):
        return True
    return False


def is_workday(d: date) -> bool:
    """判断是否为需要考勤的工作日"""
    if d in ADJUSTED_WORKDAYS:
        return True
    if d in ANNUAL_HOLIDAYS:
        return False
    # 周一到周五是工作日，周六周日是休息日
    if d.weekday() in (5, 6):
        return False
    return True


def get_workdays_in_month(year: int, month: int) -> List[date]:
    """获取指定月份的所有工作日"""
    import calendar
    last_day = calendar.monthrange(year, month)[1]

    workdays = []
    for day in range(1, last_day + 1):
        d = date(year, month, day)
        if is_workday(d):
            workdays.append(d)
    return workdays


def count_workdays_in_month(year: int, month: int) -> int:
    """计算指定月份的工作日数量（应出勤天数）"""
    return len(get_workdays_in_month(year, month))


def setup_year_holidays(year: int):
    """
    配置指定年份的法定节假日
    调用此函数来设置全年的节假日和调休工作日
    """
    global ANNUAL_HOLIDAYS, ADJUSTED_WORKDAYS

    holidays: Set[date] = set()
    adjusted: Set[date] = set()

    # ===== 2026年法定节假日 =====
    # 元旦：1月1日，放假1天
    holidays.add(date(2026, 1, 1))

    # 春节：2月17日至2月23日，放假7天，2月24日（周一）调休上班
    for day in range(17, 24):  # 2月17日到2月23日
        holidays.add(date(2026, 2, day))
    adjusted.add(date(2026, 2, 24))  # 2月24日（周一）调休上班

    # 清明节：4月4日至4月6日，放假3天
    for day in range(4, 7):
        holidays.add(date(2026, 4, day))

    # 劳动节：5月1日至5月3日，放假3天
    for day in range(1, 4):
        holidays.add(date(2026, 5, day))

    # 端午节：6月19日至6月21日，放假3天
    for day in range(19, 22):
        holidays.add(date(2026, 6, day))

    # 中秋节：10月1日至10月3日，放假3天
    for day in range(1, 4):
        holidays.add(date(2026, 10, day))

    # 国庆节：10月1日至10月7日，放假7天，10月11日（周日）调休上班
    for day in range(1, 8):
        holidays.add(date(2026, 10, day))
    adjusted.add(date(2026, 10, 11))  # 10月11日（周日）调休上班

    # ===== 2025年法定节假日（供参考）=====
    if year == 2025:
        # 元旦
        holidays.add(date(2025, 1, 1))
        # 春节：1月28日至2月4日，放假8天，1月26日（周日）、2月8日（周六）调休上班
        for day in range(28, 32):  # 1月28日到1月31日
            holidays.add(date(2025, 1, day))
        for day in range(1, 5):  # 2月1日到2月4日
            holidays.add(date(2025, 2, day))
        adjusted.add(date(2025, 1, 26))
        adjusted.add(date(2025, 2, 8))
        # 清明节
        for day in range(4, 7):
            holidays.add(date(2025, 4, day))
        # 劳动节
        for day in range(1, 5):
            holidays.add(date(2025, 5, day))
        # 端午节
        for day in range(31, 34):  # 5月31日到6月2日
            holidays.add(date(2025, 5, day))
        for day in range(1, 3):
            holidays.add(date(2025, 6, day))
        # 中秋节+国庆节：10月1日至10月7日，10月11日（周六）调休上班
        for day in range(1, 8):
            holidays.add(date(2025, 10, day))
        adjusted.add(date(2025, 10, 11))

    ANNUAL_HOLIDAYS = holidays
    ADJUSTED_WORKDAYS = adjusted


# 初始化2026年节假日配置
setup_year_holidays(2026)
