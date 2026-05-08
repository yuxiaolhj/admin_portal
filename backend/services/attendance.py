import pandas as pd
import logging
from datetime import datetime, date
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from models import AttendanceRecord, AttendanceSummary, Employee, SessionLocal
from services.feishu import FeishuClient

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

    # 迟到扣款规则（元/分钟）
    LATE_DEDUCTION_PER_MINUTE = 10.0

    def _determine_status(self, check_in_result: str, check_out_result: str, check_in_supplement: str = None, check_out_supplement: str = None) -> str:
        """根据飞书返回的打卡结果判断考勤状态"""
        # Normal - 正常
        # Late - 迟到
        # Early - 早退
        # NoNeedCheck - 不需要打卡（周末/请假）
        # Absent - 缺勤
        # GoOut - 外出
        # Leave - 请假
        # Missed - 漏打卡

        # 检查是否有请假/外出等特殊情况
        supplement = check_in_supplement or check_out_supplement or ""
        if "Leave" in str(supplement):
            return "leave"
        if "GoOut" in str(supplement):
            return "leave"

        if check_in_result == "Normal" and check_out_result == "Normal":
            return "normal"
        if check_in_result == "Late" or check_out_result == "Late":
            return "late"
        if check_in_result == "Early" or check_out_result == "Early":
            return "early"
        if check_in_result == "NoNeedCheck" and check_out_result == "NoNeedCheck":
            # 双方都不需要打卡，可能是周末
            return "normal"  # 周末算正常
        if check_in_result == "NoNeedCheck" or check_out_result == "NoNeedCheck":
            # 一方需要打卡，一方不需要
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
                else:
                    new_emp = Employee(
                        feishu_user_id=emp.get("open_id"),
                        name=emp.get("name", ""),
                        department=emp.get("department", {}).get("name", "")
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
        # 计算月末日期 (使用schedule库或直接计算)
        year, month = map(int, work_month.split("-"))
        if month == 12:
            end_year, end_month = year + 1, 1
        else:
            end_year, end_month = year, month + 1
        # 计算该月最后一天
        import calendar
        last_day = calendar.monthrange(year, month)[1]
        end_date = f"{year}-{month:02d}-{last_day:02d}"

        # 获取所有员工的employee_id
        db = SessionLocal()
        try:
            employees = db.query(Employee).filter(Employee.employee_id.isnot(None)).all()
            employee_ids = [e.employee_id for e in employees]
        finally:
            db.close()

        if not employee_ids:
            return {"status": "error", "msg": "没有员工数据，请先同步员工"}

        # 从飞书拉取原始数据
        records = self.feishu.get_attendance_records(start_date, end_date, user_ids=employee_ids)
        if not records:
            return {"status": "error", "msg": "未获取到考勤数据"}

        db = SessionLocal()
        saved = 0

        try:
            for record in records:
                # 飞书返回的字段：day (int 20260301), user_id, employee_name, records (数组)
                day_int = record.get("day")
                if not day_int:
                    continue

                # 转换日期格式：20260301 -> date object
                work_date = datetime.strptime(str(day_int), '%Y%m%d').date()

                # 从records数组提取打卡时间和状态
                checkin_time = None
                checkout_time = None
                check_in_result = None
                check_out_result = None
                punch_records = record.get("records", [])
                if punch_records:
                    rec = punch_records[0]
                    # 实际打卡时间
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
                    check_in_supplement = rec.get("check_in_result_supplement", "")
                    check_out_supplement = rec.get("check_out_result_supplement", "")

                # 判断考勤状态
                status = self._determine_status(check_in_result, check_out_result, check_in_supplement, check_out_supplement)

                # 计算迟到分钟数
                late_minutes = 0
                if status == "late" and checkin_time:
                    # 假设上班时间是9:00 (09:00:00)
                    shift_time = datetime.combine(work_date, datetime.strptime("09:00:00", "%H:%M:%S").time())
                    if checkin_time > shift_time:
                        late_minutes = int((checkin_time - shift_time).total_seconds() / 60)

                # 写入数据库
                existing = db.query(AttendanceRecord).filter(
                    AttendanceRecord.user_id == record.get("user_id"),
                    AttendanceRecord.work_date == work_date
                ).first()

                if existing:
                    existing.checkin_time = checkin_time
                    existing.checkout_time = checkout_time
                    existing.status = status
                    existing.late_minutes = late_minutes
                else:
                    new_record = AttendanceRecord(
                        user_id=record.get("user_id"),
                        work_date=work_date,
                        checkin_time=checkin_time,
                        checkout_time=checkout_time,
                        status=status,
                        late_minutes=late_minutes,
                        work_month=work_month
                    )
                    db.add(new_record)
                saved += 1

            db.commit()
            return {"status": "success", "saved": saved, "total": len(records)}
        except Exception as e:
            db.rollback()
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

    def calculate_monthly_summary(self, work_month: str) -> Dict[str, Any]:
        """
        计算月度考勤汇总
        """
        db = SessionLocal()
        try:
            # 按用户分组统计
            records = db.query(AttendanceRecord).filter(
                AttendanceRecord.work_month == work_month
            ).all()

            summaries = {}
            for r in records:
                uid = r.user_id
                if uid not in summaries:
                    summaries[uid] = {
                        "normal_days": 0,
                        "late_days": 0,
                        "absent_days": 0,
                        "leave_days": 0,
                        "late_minutes_total": 0
                    }

                status = r.status or "normal"
                if status == "normal":
                    summaries[uid]["normal_days"] += 1
                elif status == "late":
                    summaries[uid]["late_days"] += 1
                    summaries[uid]["late_minutes_total"] += r.late_minutes or 0
                elif status == "absent":
                    summaries[uid]["absent_days"] += 1
                elif status == "leave":
                    summaries[uid]["leave_days"] += 1

            # 写入汇总表
            for uid, stats in summaries.items():
                deduction = stats["late_minutes_total"] * self.LATE_DEDUCTION_PER_MINUTE

                existing = db.query(AttendanceSummary).filter(
                    AttendanceSummary.user_id == uid,
                    AttendanceSummary.work_month == work_month
                ).first()

                if existing:
                    existing.normal_days = stats["normal_days"]
                    existing.late_days = stats["late_days"]
                    existing.absent_days = stats["absent_days"]
                    existing.leave_days = stats["leave_days"]
                    existing.late_minutes_total = stats["late_minutes_total"]
                    existing.deduction_amount = deduction
                else:
                    summary = AttendanceSummary(
                        user_id=uid,
                        work_month=work_month,
                        **stats,
                        deduction_amount=deduction
                    )
                    db.add(summary)

            db.commit()
            return {"status": "success", "users_processed": len(summaries)}
        except Exception as e:
            db.rollback()
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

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
                    "department": e.department,
                    "normal_days": s.normal_days,
                    "late_days": s.late_days,
                    "absent_days": s.absent_days,
                    "leave_days": s.leave_days,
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
            headers = ["序号", "姓名"] + [str(i) for i in range(1, last_day + 1)] + ["应出勤", "实际出勤", "迟到", "早退", "请假", "旷工", "扣款", "签字"]
            for col, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col, value=header)
                cell.font = Font(bold=True)
                cell.alignment = Alignment(horizontal='center')

            # 数据行
            for row_idx, emp in enumerate(report, 2):
                ws.cell(row=row_idx, column=1, value=row_idx - 1)
                ws.cell(row=row_idx, column=2, value=emp["name"])

                # 出勤天数填 √
                for day in range(1, last_day + 1):
                    ws.cell(row=row_idx, column=day + 2, value="√")

                # 统计列
                col_idx = last_day + 3
                ws.cell(row=row_idx, column=col_idx, value=last_day)  # 应出勤
                ws.cell(row=row_idx, column=col_idx + 1, value=emp["normal_days"])  # 实际出勤
                ws.cell(row=row_idx, column=col_idx + 2, value=emp["late_days"])  # 迟到
                ws.cell(row=row_idx, column=col_idx + 3, value=0)  # 早退
                ws.cell(row=row_idx, column=col_idx + 4, value=emp["leave_days"])  # 请假
                ws.cell(row=row_idx, column=col_idx + 5, value=emp["absent_days"])  # 旷工
                ws.cell(row=row_idx, column=col_idx + 6, value=emp["deduction_amount"])  # 扣款

            # 调整列宽
            ws.column_dimensions['A'].width = 6
            ws.column_dimensions['B'].width = 10
            for i in range(3, last_day + 3):
                ws.column_dimensions[get_column_letter(i)].width = 4

            # 保存
            filename = f"/tmp/attendance_{work_month}.xlsx"
            wb.save(filename)
            return filename

        except Exception as e:
            logger.error(f"导出Excel失败: {e}")
            return None
