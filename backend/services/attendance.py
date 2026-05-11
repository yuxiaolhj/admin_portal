import pandas as pd
import logging
from datetime import datetime, date, timedelta
from typing import List, Dict, Any, Optional, Set
from sqlalchemy.orm import Session

from models import AttendanceRecord, AttendanceSummary, Employee, SessionLocal
from services.feishu import FeishuClient
from services.holiday import count_workdays_in_month

logger = logging.getLogger(__name__)


class AttendanceService:
    """考勤业务逻辑处理"""

    # 考勤状态映射
    STATUS_MAP = {
        "normal": "正常",
        "late": "迟到",
        "absent": "缺勤",
        "leave": "请假",
        "early": "早退",
        "missed": "漏打卡"
    }

    # 外出/外勤/出差关键字（用于从飞书API推断类型）
    OUTING_KEYWORDS = ["外出", "外勤", "出差", "出差申请", "外出申请"]

    # 请假类型分类
    # is_leave: 是否算请假（影响实际出勤统计）
    # is_paid: 是否带薪（带薪假不扣工资）
    LEAVE_TYPES = {
        # 带薪假（不扣工资，算请假记录）
        "年假": {"is_leave": True, "is_paid": True},
        "产假": {"is_leave": True, "is_paid": True},
        "婚假": {"is_leave": True, "is_paid": True},
        "丧假": {"is_leave": True, "is_paid": True},
        # 扣薪假（扣工资）
        "病假": {"is_leave": True, "is_paid": False},   # 按当地最低工资80%发放
        "事假": {"is_leave": True, "is_paid": False},    # 扣当日全额薪资
        "调休": {"is_leave": False, "is_paid": True},  # 调休算实际出勤（用加班时间抵）
        # 外出/外勤/出差（不算请假，算正常出勤）
        "外勤": {"is_leave": False, "is_paid": True},
        "外出": {"is_leave": False, "is_paid": True},
        "出差": {"is_leave": False, "is_paid": True},
        # 飞书API有时返回"default"，需要根据reason推断
        "default": None,  # 待推断
        "请假": {"is_leave": True, "is_paid": False},   # 默认算扣薪假
    }

    # 全勤奖相关
    FULL_ATTENDANCE_BONUS = 200.0  # 全勤奖金额

    # 补卡限制：每月最多2次
    MAX_REMEDY_PER_MONTH = 2

    # 迟到扣款规则（元/次）
    LATE_DEDUCTION_RULES = [
        (15, 10.0),    # ≤15分钟：10元
        (30, 20.0),    # 15-30分钟：20元
        (999, None),   # >30分钟：按0.5天工资扣除
    ]

    def _build_leave_map(self, start_date: str, end_date: str, user_ids: List[str] = None) -> Dict[str, Dict[str, Dict]]:
        """
        从飞书拉取请假审批记录，构建详细映射
        优先使用通用审批API（返回更准确的类型名称）

        返回结构：
        {
            employee_id: {
                date_str: {
                    'type': '年假',           # 请假类型
                    'is_leave': True,         # True=算请假，False=算正常出勤（外出/外勤/出差）
                    'is_paid': True,          # 是否带薪
                    'is_morning_leave': True, # 上午请假
                    'is_afternoon_leave': False # 下午请假
                }
            }
        }
        """
        leave_map: Dict[str, Dict[str, Dict]] = {}  # {employee_id: {date_str: {...}}}

        # 外出/外勤/出差关键字
        OUTING_KEYWORDS = ["外出", "外勤", "出差", "出差申请", "外出申请"]

        # 优先尝试通用审批API（返回更准确的类型名称）
        general_approvals = self.feishu.get_general_leave_approvals(start_date, end_date, user_ids)

        if general_approvals:
            logger.info(f"通用审批API返回: {len(general_approvals)} 条")
            for instance in general_approvals:
                task_list = instance.get("task_list", []) or []
                for task in task_list:
                    approval_name = instance.get("approval_name", "")
                    user_id = task.get("user_id")
                    if not user_id:
                        continue

                    start_time_str = task.get("start_time", "")
                    end_time_str = task.get("end_time", "")

                    # 根据approval_name判断类型
                    if any(kw in approval_name for kw in OUTING_KEYWORDS):
                        leave_type = "外出"
                    else:
                        leave_type = approval_name or "请假"

                    if not start_time_str or not end_time_str:
                        continue

                    try:
                        start_dt = datetime.strptime(start_time_str, "%Y-%m-%d %H:%M:%S")
                        end_dt = datetime.strptime(end_time_str, "%Y-%m-%d %H:%M:%S")

                        current = start_dt.date()
                        end = end_dt.date()
                        while current <= end:
                            date_str = current.strftime("%Y%m%d")
                            is_morning = start_dt.hour <= 12 if current == start_dt.date() else True
                            is_afternoon = end_dt.hour >= 13 or (end_dt.hour == 12 and end_dt.minute > 0) if current == end_dt.date() else True

                            leave_info = self.LEAVE_TYPES.get(leave_type, {"is_leave": True, "is_paid": False})

                            if user_id not in leave_map:
                                leave_map[user_id] = {}
                            leave_map[user_id][date_str] = {
                                'type': leave_type,
                                'is_leave': leave_info.get("is_leave", True),
                                'is_paid': leave_info.get("is_paid", False),
                                'is_morning_leave': is_morning,
                                'is_afternoon_leave': is_afternoon
                            }
                            current = date.fromordinal(current.toordinal() + 1)
                    except Exception as e:
                        logger.warning(f"解析通用审批时间失败: {start_time_str}-{end_time_str}, {e}")
                        continue
        else:
            # 回退到旧API
            logger.info("通用审批API无数据，回退到旧API")

            # 飞书API日期范围限制30天，需要分段查询
            start_dt = datetime.strptime(start_date, '%Y-%m-%d')
            end_dt = datetime.strptime(end_date, '%Y-%m-%d')

            # 分段查询：每段不超过30天
            current_start = start_dt
            all_approvals = []
            while current_start <= end_dt:
                # 计算本段结束日期（最多30天）
                current_end = current_start + timedelta(days=29)
                if current_end > end_dt:
                    current_end = end_dt

                segment_start_str = current_start.strftime('%Y-%m-%d')
                segment_end_str = current_end.strftime('%Y-%m-%d')

                approvals = self.feishu.get_leave_approvals(segment_start_str, segment_end_str, user_ids)
                all_approvals.extend(approvals)

                # 移动到下一天开始
                current_start = current_end + timedelta(days=1)

            logger.info(f"请假审批记录: {len(all_approvals)} 条")

            for approval in all_approvals:
                employee_id = approval.get("user_id")
                if not employee_id:
                    continue

                # 区分outs和leaves：outs是外出，leaves是请假
                outs_list = approval.get("outs") or []
                leaves_list = approval.get("leaves") or []
                has_outs = bool(outs_list)

                # 优先处理outs（外出），其次处理leaves（请假）
                combined_leaves = outs_list + leaves_list
                if not combined_leaves:
                    continue

                logger.info(f"  审批记录: employee_id={employee_id}, has_outs={has_outs}, outs_count={len(outs_list)}, leaves_count={len(leaves_list)}")

                for leave in combined_leaves:
                    start_time_str = leave.get("start_time", "")
                    end_time_str = leave.get("end_time", "")
                    leave_type = leave.get("i18n_names", {}).get("ch", "未知")
                    reason = leave.get("reason", "")

                    # 如果来自outs字段，直接设为外出类型
                    if leave in outs_list:
                        leave_type = "外出"

                    if not start_time_str or not end_time_str:
                        continue

                    try:
                        leave_start_dt = datetime.strptime(start_time_str, "%Y-%m-%d %H:%M:%S")
                        leave_end_dt = datetime.strptime(end_time_str, "%Y-%m-%d %H:%M:%S")

                        current = leave_start_dt.date()
                        end = leave_end_dt.date()
                        while current <= end:
                            date_str = current.strftime("%Y%m%d")

                            # 判断当天上午是否请假
                            if current == leave_start_dt.date():
                                is_morning = leave_start_dt.hour <= 12
                            else:
                                is_morning = True

                            # 判断当天下午是否请假
                            if current == leave_end_dt.date():
                                is_afternoon = leave_end_dt.hour >= 13 or (leave_end_dt.hour == 12 and leave_end_dt.minute > 0)
                            else:
                                is_afternoon = True

                            # 判断是否算请假（还是算正常出勤）
                            leave_type_key = leave_type
                            if leave_type == "default":
                                reason_lower = reason.lower()
                                if any(kw in reason_lower for kw in OUTING_KEYWORDS):
                                    leave_type_key = "外出"
                                else:
                                    leave_type_key = "请假"

                            leave_type_info = self.LEAVE_TYPES.get(leave_type_key, {"is_leave": True, "is_paid": False})

                            if employee_id not in leave_map:
                                leave_map[employee_id] = {}
                            leave_map[employee_id][date_str] = {
                                'type': leave_type_key,
                                'is_leave': leave_type_info.get("is_leave", True),
                                'is_paid': leave_type_info.get("is_paid", False),
                                'is_morning_leave': is_morning,
                                'is_afternoon_leave': is_afternoon
                            }
                            logger.info(f"  DEBUG: employee_id={employee_id}, date={date_str}, type={leave_type_key}, is_leave={leave_type_info.get('is_leave')}, is_paid={leave_type_info.get('is_paid')}")

                            current = date.fromordinal(current.toordinal() + 1)

                    except Exception as e:
                        logger.warning(f"解析请假时间失败: {start_time_str} - {end_time_str}, error: {e}")
                        continue

        total_days = sum(len(v) for v in leave_map.values())
        real_leave_days = sum(
            0.5 for emp_data in leave_map.values()
            for day_data in emp_data.values()
            if day_data['is_leave']
            for half in (['morning'] if day_data['is_morning_leave'] else []) + (['afternoon'] if day_data['is_afternoon_leave'] else [])
        )
        logger.info(f"请假记录映射: {len(leave_map)} 人，共 {total_days} 人天次，其中算请假 {real_leave_days} 天")
        return leave_map

    def _build_remedy_map(self, start_date: str, end_date: str, user_ids: List[str] = None) -> Dict[str, Dict[str, Dict]]:
        """
        从飞书拉取补卡审批记录，构建详细映射

        返回结构：
        {
            employee_id: {
                date_str: {
                    'is_morning_remedied': True,  # 上班卡补卡
                    'is_afternoon_remedied': True  # 下班卡补卡
                }
            }
        }

        飞书补卡API返回结构：
        {
          "user_id": "xxx",
          "remedy_date": 20260408,
          "punch_no": 0,
          "work_type": 1,  # 1=上班卡, 2=下班卡
          "status": 2  # 2=已通过
        }
        """
        remedy_map: Dict[str, Dict[str, Dict]] = {}  # {employee_id: {date_str: {...}}}

        # 构建 feishu_user_id -> employee_id 的映射
        db = SessionLocal()
        try:
            employees = db.query(Employee).filter(Employee.employee_id.isnot(None)).all()
            feishu_to_employee = {e.feishu_user_id: e.employee_id for e in employees}
        finally:
            db.close()

        # 转换日期为时间戳（秒级）
        start_dt = datetime.strptime(start_date, '%Y-%m-%d')
        end_dt = datetime.strptime(end_date, '%Y-%m-%d')
        start_ts = int(start_dt.timestamp())
        end_ts = int(end_dt.timestamp())

        remedies = self.feishu.get_remedy_records(start_ts, end_ts, user_ids)

        logger.info(f"补卡审批记录: {len(remedies)} 条")

        for remedy in remedies:
            feishu_user_id = remedy.get("user_id")
            if not feishu_user_id:
                continue

            # 将飞书feishu_user_id转换为我们的employee_id
            employee_id = feishu_to_employee.get(feishu_user_id, feishu_user_id)

            remedy_date_str = str(remedy.get("remedy_date", ""))
            work_type = remedy.get("work_type")  # 1=上班卡, 2=下班卡
            status = remedy.get("status")  # 2=已通过

            if not remedy_date_str or status != 2:
                continue  # 只处理已通过的补卡

            # 存入map
            if employee_id not in remedy_map:
                remedy_map[employee_id] = {}

            if remedy_date_str not in remedy_map[employee_id]:
                remedy_map[employee_id][remedy_date_str] = {
                    'is_morning_remedied': False,
                    'is_afternoon_remedied': False
                }

            if work_type == 1:
                remedy_map[employee_id][remedy_date_str]['is_morning_remedied'] = True
                logger.info(f"  DEBUG: employee_id={employee_id}, date={remedy_date_str}, 补上班卡")
            elif work_type == 2:
                remedy_map[employee_id][remedy_date_str]['is_afternoon_remedied'] = True
                logger.info(f"  DEBUG: employee_id={employee_id}, date={remedy_date_str}, 补下班卡")

        total = sum(len(v) for v in remedy_map.values())
        logger.info(f"补卡记录映射: {len(remedy_map)} 人，共 {total} 条")
        return remedy_map

    def _determine_status(self, check_in_result: str, check_out_result: str,
                         check_in_supplement: str = None, check_out_supplement: str = None,
                         is_leave: bool = False, is_remedied: bool = False) -> str:
        """
        根据飞书返回的打卡结果判断考勤状态

        优先级（从高到低）：
        1. 请假（有请假审批记录）-> 请假
        2. 补卡（已通过的补卡审批）-> 正常（不算缺卡）
        3. 打卡结果 -> 正常/迟到/早退/缺勤/漏打卡
        """
        # Normal - 正常
        # Late - 迟到
        # Early - 早退
        # NoNeedCheck - 不需要打卡（周末/请假）
        # Absent - 缺勤
        # GoOut - 外出
        # Leave - 请假
        # Missed - 漏打卡

        # ★★★ 优先级1：请假 ★★★
        if is_leave:
            return "leave"

        # 检查是否有请假/外出等特殊情况（兜底）
        supplement = check_in_supplement or check_out_supplement or ""
        if "Leave" in str(supplement):
            return "leave"
        if "GoOut" in str(supplement):
            return "leave"

        # ★★★ 优先级2：补卡（补卡通过后不算缺勤/漏打卡）★★★
        if is_remedied:
            # 如果有补卡，Absent/Missed 都算正常
            return "normal"

        if check_in_result == "Normal" and check_out_result == "Normal":
            return "normal"
        if check_in_result == "Late" or check_out_result == "Late":
            return "late"
        if check_in_result == "Early" or check_out_result == "Early":
            return "early"
        if check_in_result == "NoNeedCheck" and check_out_result == "NoNeedCheck":
            return "normal"  # 周末算正常
        if check_in_result == "NoNeedCheck" or check_out_result == "NoNeedCheck":
            return "normal"
        if check_in_result == "Absent" or check_out_result == "Absent":
            return "absent"
        if check_in_result == "Missed" or check_out_result == "Missed":
            return "missed"
        if not check_in_result and not check_out_result:
            return "absent"
        return "normal"

    def __init__(self):
        self.feishu = FeishuClient()

    def sync_employees(self) -> Dict[str, Any]:
        """同步员工列表到本地数据库"""
        employees = self.feishu.get_employees()
        db = SessionLocal()
        synced = 0

        try:
            for emp in employees:
                # 查找或创建员工记录
                existing = db.query(Employee).filter(
                    Employee.feishu_user_id == emp.get("open_id")
                ).first()

                if existing:
                    existing.name = emp.get("name", existing.name)
                    existing.department = emp.get("department", {}).get("name", "")
                    # 更新 employee_id 为数字ID（用于考勤API）
                    if emp.get("user_id_numeric"):
                        existing.employee_id = emp.get("user_id_numeric")
                else:
                    new_emp = Employee(
                        feishu_user_id=emp.get("open_id"),
                        name=emp.get("name", ""),
                        department=emp.get("department", {}).get("name", ""),
                        employee_id=emp.get("user_id_numeric") or emp.get("open_id")
                    )
                    db.add(new_emp)
                synced += 1

            db.commit()
            return {"status": "success", "synced": synced, "total": len(employees)}
        except Exception as e:
            db.rollback()
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

    def sync_monthly_attendance(self, work_month: str) -> Dict[str, Any]:
        """
        同步指定月份的考勤数据
        :param work_month: 格式 '2026-05'
        """
        start_date = f"{work_month}-01"
        year, month = map(int, work_month.split("-"))
        import calendar
        last_day = calendar.monthrange(year, month)[1]
        end_date = f"{year}-{month:02d}-{last_day:02d}"

        # 获取所有员工的employee_id（飞书考勤API用employee_id类型）
        db = SessionLocal()
        try:
            employees = db.query(Employee).filter(Employee.employee_id.isnot(None)).all()
            employee_ids = [e.employee_id for e in employees]
            # 构建 employee_id -> employee_id 的映射（用于API调用）
            employee_to_employee = {e.employee_id: e.employee_id for e in employees}
            # 构建 feishu_user_id -> employee_id 的映射
            feishu_to_employee = {e.feishu_user_id: e.employee_id for e in employees}
        finally:
            db.close()

        if not employee_ids:
            return {"status": "error", "msg": "没有员工数据，请先同步员工"}

        # 请假记录查询范围：上月15日到下月15日（覆盖跨月审批）
        # 注意：飞书API限制最多30天，所以分两次查询
        leave_start_year = year if month > 1 else year - 1
        leave_start_month = month - 1 if month > 1 else 12
        leave_end_year = year if month < 12 else year + 1
        leave_end_month = month + 1 if month < 12 else 1
        leave_start_date = f"{leave_start_year}-{leave_start_month:02d}-15"
        leave_end_date = f"{leave_end_year}-{leave_end_month:02d}-15"

        # 优先级1：拉取请假记录（分两次查询以满足30天限制）
        leave_map = self._build_leave_map(leave_start_date, leave_end_date, employee_ids)

        # 优先级2：拉取补卡记录
        remedy_map = self._build_remedy_map(start_date, end_date, employee_ids)

        # 从飞书拉取原始考勤数据
        records = self.feishu.get_attendance_records(start_date, end_date, user_ids=employee_ids)
        if not records:
            return {"status": "error", "msg": "未获取到考勤数据"}

        # 构建 numeric_user_id -> employee_id 的映射（供后续使用）
        # 同时保留 feishu_user_id -> employee_id 的映射

        db = SessionLocal()
        saved = 0

        try:
            for record in records:
                day_int = record.get("day")
                if not day_int:
                    continue

                work_date = datetime.strptime(str(day_int), '%Y%m%d').date()
                feishu_user_id = record.get("user_id")
                date_str = str(day_int)

                # 将飞书user_id转换为我们的employee_id
                user_id = feishu_to_employee.get(feishu_user_id, feishu_user_id)

                # 获取请假和补卡信息
                leave_info = leave_map.get(user_id, {}).get(date_str, {})
                remedy_info = remedy_map.get(user_id, {}).get(date_str, {})

                # 从records数组提取打卡时间和状态
                checkin_time = None
                checkout_time = None
                check_in_result = None
                check_out_result = None

                punch_records = record.get("records", [])
                if punch_records:
                    rec = punch_records[0]
                    check_in_record = rec.get("check_in_record", {})
                    check_out_record = rec.get("check_out_record", {})
                    if check_in_record.get("check_time"):
                        try:
                            checkin_time = datetime.fromtimestamp(int(check_in_record["check_time"]))
                        except:
                            pass
                    if check_out_record.get("check_time"):
                        try:
                            checkout_time = datetime.fromtimestamp(int(check_out_record["check_time"]))
                        except:
                            pass
                    check_in_result = rec.get("check_in_result", "")
                    check_out_result = rec.get("check_out_result", "")

                # 新的状态判断逻辑：
                # 1. 先确定上午/下午是否请假
                # 2. 如果请假了上午/下午，就算请假（不算缺勤）
                # 3. 如果没请假，看补卡（补卡了就不算缺勤）
                # 4. 最后才按打卡结果判断

                is_morning_leave = leave_info.get('is_morning_leave', False)
                is_afternoon_leave = leave_info.get('is_afternoon_leave', False)
                leave_type = leave_info.get('type', None)
                is_leave = leave_info.get('is_leave', True)  # 是否算请假

                is_morning_remedied = remedy_info.get('is_morning_remedied', False)
                is_afternoon_remedied = remedy_info.get('is_afternoon_remedied', False)

                # 判断上午状态
                morning_status = "normal"
                if is_morning_leave:
                    if is_leave:
                        morning_status = "leave"
                    else:
                        # 外勤/外出/出差不算请假，算正常出勤
                        morning_status = "normal"
                elif check_in_result in ("Absent", "Missed"):
                    if is_morning_remedied:
                        morning_status = "normal"  # 补卡了算正常
                    else:
                        morning_status = check_in_result
                elif check_in_result == "Late":
                    morning_status = "late"
                elif check_in_result == "Normal":
                    morning_status = "normal"
                elif check_in_result == "NoNeedCheck":
                    # 不需要打卡（可能是产假、病假等长假，或数据未同步）
                    if work_date.weekday() < 5:  # 工作日不需要打卡视为请假
                        morning_status = "leave"
                        leave_type = leave_type or "请假"  # 默认为"请假"，不是"产假"
                elif check_in_result is None or check_in_result == "":
                    if work_date.weekday() < 5 and not is_morning_remedied:
                        morning_status = "leave"
                        leave_type = leave_type or "请假"

                # 判断下午状态
                afternoon_status = "normal"
                if is_afternoon_leave:
                    if is_leave:
                        afternoon_status = "leave"
                    else:
                        # 外勤/外出/出差不算请假，算正常出勤
                        afternoon_status = "normal"
                elif check_out_result in ("Absent", "Missed"):
                    if is_afternoon_remedied:
                        afternoon_status = "normal"  # 补卡了算正常
                    else:
                        afternoon_status = check_out_result
                elif check_out_result == "Late":
                    afternoon_status = "late"
                elif check_out_result == "Normal":
                    afternoon_status = "normal"
                elif check_out_result == "NoNeedCheck":
                    if work_date.weekday() < 5:
                        afternoon_status = "leave"
                        leave_type = leave_type or "请假"
                elif check_out_result is None or check_out_result == "":
                    if work_date.weekday() < 5 and not is_afternoon_remedied:
                        afternoon_status = "leave"
                        leave_type = leave_type or "请假"

                # 计算迟到分钟数（只有正常上班才算迟到）
                late_minutes = 0
                if morning_status == "late" and checkin_time:
                    shift_time = datetime.combine(work_date, datetime.strptime("09:00:00", "%H:%M:%S").time())
                    if checkin_time > shift_time:
                        late_minutes = int((checkin_time - shift_time).total_seconds() / 60)

                # 写入数据库
                existing = db.query(AttendanceRecord).filter(
                    AttendanceRecord.user_id == user_id,
                    AttendanceRecord.work_date == work_date
                ).first()

                if existing:
                    existing.checkin_time = checkin_time
                    existing.checkout_time = checkout_time
                    existing.late_minutes = late_minutes
                    existing.leave_type = leave_type
                    existing.is_morning_leave = is_morning_leave
                    existing.is_afternoon_leave = is_afternoon_leave
                    existing.morning_status = morning_status
                    existing.afternoon_status = afternoon_status
                    existing.is_remedied_morning = is_morning_remedied
                    existing.is_remedied_afternoon = is_afternoon_remedied
                    saved += 1
                else:
                    new_record = AttendanceRecord(
                        user_id=user_id,
                        work_date=work_date,
                        checkin_time=checkin_time,
                        checkout_time=checkout_time,
                        status="",
                        late_minutes=late_minutes,
                        leave_type=leave_type,
                        is_morning_leave=is_morning_leave,
                        is_afternoon_leave=is_afternoon_leave,
                        morning_status=morning_status,
                        afternoon_status=afternoon_status,
                        is_remedied_morning=is_morning_remedied,
                        is_remedied_afternoon=is_afternoon_remedied,
                        work_month=work_month
                    )
                    db.add(new_record)
                    saved += 1

            db.commit()
            logger.info(f"考勤同步完成(第一阶段): 保存 {saved} 条记录")

            # 第二阶段：对每一个有请假/外出的员工，检查是否所有请假日都已写入记录
            # 如果某天只有请假/外出记录（没有打卡数据），需要补充写入数据库
            logger.info(f"第二阶段：处理 {len(leave_map)} 个员工的请假/外出记录")
            for emp_id, emp_leave_map in leave_map.items():
                for date_str, leave_info in emp_leave_map.items():
                    work_date = datetime.strptime(date_str, '%Y%m%d').date()
                    is_leave = leave_info.get('is_leave', True)
                    is_morning_leave = leave_info.get('is_morning_leave', False)
                    is_afternoon_leave = leave_info.get('is_afternoon_leave', False)
                    leave_type = leave_info.get('type', None)
                    logger.info(f"  处理请假记录: emp_id={emp_id}, date={date_str}, type={leave_type}, is_leave={is_leave}, morning={is_morning_leave}, afternoon={is_afternoon_leave}")

                    # 检查这一天是否已经有记录
                    existing = db.query(AttendanceRecord).filter(
                        AttendanceRecord.user_id == emp_id,
                        AttendanceRecord.work_date == work_date
                    ).first()

                    is_leave = leave_info.get('is_leave', True)
                    is_morning_leave = leave_info.get('is_morning_leave', False)
                    is_afternoon_leave = leave_info.get('is_afternoon_leave', False)
                    leave_type = leave_info.get('type', None)

                    if existing:
                        # 更新请假状态
                        existing.leave_type = leave_type
                        existing.is_morning_leave = is_morning_leave
                        existing.is_afternoon_leave = is_afternoon_leave
                        # 只有算请假的才设置状态为leave，外出/出差/外勤算正常出勤
                        if is_leave:
                            if is_morning_leave:
                                existing.morning_status = "leave"
                            if is_afternoon_leave:
                                existing.afternoon_status = "leave"
                        else:
                            # 外出/出差/外勤：算正常出勤
                            if is_morning_leave:
                                existing.morning_status = "normal"
                            if is_afternoon_leave:
                                existing.afternoon_status = "normal"
                        saved += 1
                    else:
                        # 只有请假/外出，没有打卡记录的日子
                        # 创建新记录，状态根据是否算请假决定
                        new_record = AttendanceRecord(
                            user_id=emp_id,
                            work_date=work_date,
                            checkin_time=None,
                            checkout_time=None,
                            status="",
                            late_minutes=0,
                            leave_type=leave_type,
                            is_morning_leave=is_morning_leave,
                            is_afternoon_leave=is_afternoon_leave,
                            morning_status="leave" if (is_morning_leave and is_leave) else "normal",
                            afternoon_status="leave" if (is_afternoon_leave and is_leave) else "normal",
                            work_month=work_month
                        )
                        db.add(new_record)
                        saved += 1

            db.commit()
            logger.info(f"考勤同步完成: 保存 {saved} 条记录")
            return {"status": "success", "saved": saved, "total": len(records)}
        except Exception as e:
            db.rollback()
            logger.error(f"考勤同步异常: {e}")
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

    def calculate_monthly_summary(self, work_month: str) -> Dict[str, Any]:
        """
        计算月度考勤汇总
        支持半天统计：上午/下午分别计算

        迟到扣款规则：
        - ≤15分钟：10元/次
        - 15-30分钟：20元/次
        - >30分钟：按0.5天工资扣除
        """
        # 计算应出勤工作日
        year, month = map(int, work_month.split("-"))
        expected_work_days = count_workdays_in_month(year, month)

        db = SessionLocal()
        try:
            # 按用户分组统计
            records = db.query(AttendanceRecord).filter(
                AttendanceRecord.work_month == work_month
            ).all()

            # 获取所有员工的基本工资，用于计算 >30分钟 的扣款
            employees = db.query(Employee).filter(Employee.employee_id.isnot(None)).all()
            base_salary_map = {e.employee_id: float(e.base_salary or 0) for e in employees}

            # 收集所有有记录的用户ID
            user_ids = set(r.user_id for r in records)

            summaries = {}
            # 初始化用户汇总数据
            for uid in user_ids:
                summaries[uid] = {
                    "normal_days": 0.0,
                    "late_days": 0,
                    "absent_days": 0.0,
                    "leave_days": 0.0,
                    "leave_types_summary": {},
                    "late_minutes_total": 0,
                    "late_deduction_total": 0.0,
                    "base_salary": base_salary_map.get(uid, 0),
                    "has_leave": False,  # 是否有请假
                    "has_late": False,   # 是否有迟到
                }

            # 按用户分组统计
            records = db.query(AttendanceRecord).filter(
                AttendanceRecord.work_month == work_month
            ).all()

            for r in records:
                uid = r.user_id
                if uid not in summaries:
                    continue

                # 判断是否工作日（周末不计入实际出勤）
                is_workday = self._is_workday(r)

                # 判断上午状态并统计
                morning_status = self._get_half_day_status(r, is_morning=True)
                if morning_status == "normal":
                    if is_workday:  # 只有工作日才计入正常出勤
                        summaries[uid]["normal_days"] += 0.5
                elif morning_status == "late":
                    if is_workday:
                        summaries[uid]["normal_days"] += 0.5
                    summaries[uid]["late_days"] += 1
                    summaries[uid]["late_minutes_total"] += r.late_minutes or 0
                    summaries[uid]["has_late"] = True
                    # 计算扣款
                    deduction = self._calculate_late_deduction(r.late_minutes or 0, summaries[uid]["base_salary"])
                    summaries[uid]["late_deduction_total"] += deduction
                elif morning_status == "absent":
                    if is_workday:
                        summaries[uid]["absent_days"] += 0.5
                elif morning_status == "leave":
                    summaries[uid]["has_leave"] = True
                    leave_type_key = r.leave_type or "请假"
                    leave_info = self.LEAVE_TYPES.get(leave_type_key, {"is_leave": True, "is_paid": False})

                    if leave_type_key == "调休":
                        # 调休：算出勤（正常工资），但算请假（影响全勤奖）
                        if is_workday:
                            summaries[uid]["normal_days"] += 0.5
                        summaries[uid]["leave_days"] += 0.5
                        summaries[uid]["leave_types_summary"]["调休"] = summaries[uid]["leave_types_summary"].get("调休", 0.0) + 0.5
                    elif r.is_morning_leave and not leave_info.get("is_leave", True):
                        # 外出/出差/外勤：算出勤，不算请假（不影响全勤奖）
                        if is_workday:
                            summaries[uid]["normal_days"] += 0.5
                    else:
                        # 其他请假（年假/病假/事假等）：不算出勤，算请假（影响全勤奖）
                        if is_workday:
                            summaries[uid]["leave_days"] += 0.5
                        if leave_type_key:
                            if leave_type_key not in summaries[uid]["leave_types_summary"]:
                                summaries[uid]["leave_types_summary"][leave_type_key] = 0.0
                            if is_workday:
                                summaries[uid]["leave_types_summary"][leave_type_key] += 0.5

                # 判断下午状态并统计
                afternoon_status = self._get_half_day_status(r, is_morning=False)
                if afternoon_status == "normal":
                    if is_workday:
                        summaries[uid]["normal_days"] += 0.5
                elif afternoon_status == "late":
                    if is_workday:
                        summaries[uid]["normal_days"] += 0.5
                    summaries[uid]["late_days"] += 1
                    summaries[uid]["late_minutes_total"] += r.late_minutes or 0
                    summaries[uid]["has_late"] = True
                elif afternoon_status == "absent":
                    if is_workday:
                        summaries[uid]["absent_days"] += 0.5
                elif afternoon_status == "leave":
                    summaries[uid]["has_leave"] = True
                    leave_type_key = r.leave_type or "请假"
                    leave_info = self.LEAVE_TYPES.get(leave_type_key, {"is_leave": True, "is_paid": False})

                    if leave_type_key == "调休":
                        # 调休：算出勤（正常工资），但算请假（影响全勤奖）
                        if is_workday:
                            summaries[uid]["normal_days"] += 0.5
                        summaries[uid]["leave_days"] += 0.5
                        summaries[uid]["leave_types_summary"]["调休"] = summaries[uid]["leave_types_summary"].get("调休", 0.0) + 0.5
                    elif r.is_afternoon_leave and not leave_info.get("is_leave", True):
                        # 外出/出差/外勤：算出勤，不算请假（不影响全勤奖）
                        if is_workday:
                            summaries[uid]["normal_days"] += 0.5
                    else:
                        # 其他请假（年假/病假/事假等）：不算出勤，算请假（影响全勤奖）
                        if is_workday:
                            summaries[uid]["leave_days"] += 0.5
                        if leave_type_key:
                            if leave_type_key not in summaries[uid]["leave_types_summary"]:
                                summaries[uid]["leave_types_summary"][leave_type_key] = 0.0
                            if is_workday:
                                summaries[uid]["leave_types_summary"][leave_type_key] += 0.5

            # 写入汇总表
            for uid, stats in summaries.items():
                # 将请假类型汇总转换为字符串
                leave_types_str = ",".join([f"{k}:{v}天" for k, v in stats["leave_types_summary"].items()])

                # 计算考勤工资（全勤奖200元）
                # 全勤奖条件：全月无请假（任何类型）、无迟到、无缺卡
                # 注意：调休虽然算出勤（全勤奖时算请假）、外出/出差不算请假
                has_any_leave = len(stats["leave_types_summary"]) > 0
                has_late = stats["has_late"]
                has_absent = stats["absent_days"] > 0

                if has_any_leave or has_late or has_absent:
                    # 有请假、迟到或缺卡：失去全勤奖，只扣迟到款
                    attendance_wage = -stats["late_deduction_total"]
                else:
                    # 满足全勤条件：+200元
                    attendance_wage = 200.0

                existing = db.query(AttendanceSummary).filter(
                    AttendanceSummary.user_id == uid,
                    AttendanceSummary.work_month == work_month
                ).first()

                if existing:
                    existing.expected_work_days = expected_work_days
                    existing.normal_days = stats["normal_days"]
                    existing.late_days = stats["late_days"]
                    existing.absent_days = stats["absent_days"]
                    existing.leave_days = stats["leave_days"]
                    existing.leave_types = leave_types_str
                    existing.late_minutes_total = stats["late_minutes_total"]
                    existing.deduction_amount = attendance_wage  # 改为考勤工资
                else:
                    summary = AttendanceSummary(
                        user_id=uid,
                        work_month=work_month,
                        expected_work_days=expected_work_days,
                        normal_days=stats["normal_days"],
                        late_days=stats["late_days"],
                        absent_days=stats["absent_days"],
                        leave_days=stats["leave_days"],
                        leave_types=leave_types_str,
                        late_minutes_total=stats["late_minutes_total"],
                        deduction_amount=attendance_wage  # 改为考勤工资
                    )
                    db.add(summary)

            db.commit()
            return {"status": "success", "users_processed": len(summaries), "expected_work_days": expected_work_days}
        except Exception as e:
            db.rollback()
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

    def _calculate_late_deduction(self, late_minutes: int, base_salary: float) -> float:
        """
        计算迟到扣款（分级制）
        - ≤15分钟：10元/次
        - 15-30分钟：20元/次
        - >30分钟：按0.5天工资扣除
        """
        if late_minutes <= 0:
            return 0.0
        elif late_minutes <= 15:
            return 10.0
        elif late_minutes <= 30:
            return 20.0
        else:
            # >30分钟，按0.5天工资扣除
            # 月薪 / 月工作天数 / 2 = 0.5天工资
            # 假设月工作天数 = 21.75 天
            daily_salary = base_salary / 21.75
            half_day_salary = daily_salary / 2
            return round(half_day_salary, 2)

    def _is_workday(self, record: AttendanceRecord) -> bool:
        """判断当天是否为工作日（排除周末）"""
        # 如果 record 的 work_date 是周末，不计入正常出勤统计
        from datetime import date
        if hasattr(record, 'work_date') and isinstance(record.work_date, date):
            # 0=Monday, 6=Sunday
            return record.work_date.weekday() < 5
        return True

    def _get_half_day_status(self, record: AttendanceRecord, is_morning: bool) -> str:
        """
        判断半天状态
        优先级：
        1. 请假 → leave
        2. 补卡（已批准）→ normal
        3. 原始打卡结果 → normal/late/absent/missed
        """
        if is_morning:
            if record.is_morning_leave:
                return "leave"
            if record.is_remedied_morning:
                return "normal"
            return record.morning_status or "normal"
        else:
            if record.is_afternoon_leave:
                return "leave"
            if record.is_remedied_afternoon:
                return "normal"
            return record.afternoon_status or "normal"

    def get_monthly_report(self, work_month: str) -> List[Dict[str, Any]]:
        """获取月度考勤报表（用于前端展示）"""
        db = SessionLocal()
        try:
            results = db.query(
                AttendanceSummary, Employee
            ).join(
                Employee, AttendanceSummary.user_id == Employee.employee_id
            ).filter(
                AttendanceSummary.work_month == work_month
            ).all()

            return [
                {
                    "user_id": s.user_id,
                    "name": e.name,
                    "expected_work_days": float(s.expected_work_days or 0),
                    "normal_days": float(s.normal_days or 0),
                    "late_days": s.late_days,
                    "absent_days": float(s.absent_days or 0),
                    "leave_days": float(s.leave_days or 0),
                    "leave_types": s.leave_types or "",
                    "late_minutes_total": s.late_minutes_total,
                    "deduction_amount": float(s.deduction_amount or 0),
                    "confirmed": s.confirmed == 1,
                    "work_month": s.work_month
                }
                for s, e in results
            ]
        finally:
            db.close()

    def export_excel(self, work_month: str) -> Optional[str]:
        """导出月度考勤Excel报表"""
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
            from openpyxl.utils import get_column_letter

            year, month = map(int, work_month.split("-"))
            import calendar
            last_day = calendar.monthrange(year, month)[1]

            # 获取汇总数据
            report = self.get_monthly_report(work_month)
            if not report:
                return None

            wb = Workbook()
            ws = wb.active
            ws.title = f"{month}月考勤"

            # 表头
            headers = ["序号", "姓名", "应出勤", "实际出勤", "迟到", "早退", "请假", "旷工", "扣款", "签字"]
            for col, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col, value=header)
                cell.font = Font(bold=True)
                cell.alignment = Alignment(horizontal='center')

            # 数据行
            for row_idx, emp in enumerate(report, 2):
                ws.cell(row=row_idx, column=1, value=row_idx - 1)
                ws.cell(row=row_idx, column=2, value=emp["name"])
                ws.cell(row=row_idx, column=3, value=emp["expected_work_days"])  # 应出勤
                ws.cell(row=row_idx, column=4, value=emp["normal_days"])  # 实际出勤
                ws.cell(row=row_idx, column=5, value=emp["late_days"])  # 迟到
                ws.cell(row=row_idx, column=6, value=0)  # 早退
                ws.cell(row=row_idx, column=7, value=emp["leave_days"])  # 请假
                ws.cell(row=row_idx, column=8, value=emp["absent_days"])  # 旷工
                ws.cell(row=row_idx, column=9, value=emp["deduction_amount"])  # 扣款

            # 调整列宽
            ws.column_dimensions['A'].width = 6
            ws.column_dimensions['B'].width = 10
            for i in range(3, 10):
                ws.column_dimensions[get_column_letter(i)].width = 10

            # 保存
            filename = f"/tmp/attendance_{work_month}.xlsx"
            wb.save(filename)
            return filename

        except Exception as e:
            logger.error(f"导出Excel失败: {e}")
            return None
