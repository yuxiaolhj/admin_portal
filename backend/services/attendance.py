import pandas as pd
from datetime import datetime, date
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from models import AttendanceRecord, AttendanceSummary, Employee, SessionLocal
from services.feishu import FeishuClient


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

                # 从records数组提取打卡时间
                checkin_time = None
                checkout_time = None
                punch_records = record.get("records", [])
                if punch_records:
                    rec = punch_records[0]
                    # check_in_shift_time 是时间戳字符串
                    checkin_ts = rec.get("check_in_shift_time")
                    checkout_ts = rec.get("check_out_shift_time")
                    if checkin_ts:
                        try:
                            checkin_time = datetime.fromtimestamp(int(checkin_ts))
                        except:
                            pass
                    if checkout_ts:
                        try:
                            checkout_time = datetime.fromtimestamp(int(checkout_ts))
                        except:
                            pass

                # 写入数据库
                existing = db.query(AttendanceRecord).filter(
                    AttendanceRecord.user_id == record.get("user_id"),
                    AttendanceRecord.work_date == work_date
                ).first()

                if existing:
                    existing.checkin_time = checkin_time
                    existing.checkout_time = checkout_time
                else:
                    new_record = AttendanceRecord(
                        user_id=record.get("user_id"),
                        work_date=work_date,
                        checkin_time=checkin_time,
                        checkout_time=checkout_time,
                        status="normal",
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
