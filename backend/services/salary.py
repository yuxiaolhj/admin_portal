import logging
from typing import Dict, Any, List
from datetime import datetime
from sqlalchemy.orm import Session

from models import Employee, AttendanceSummary, SalaryRecord, SessionLocal

logger = logging.getLogger(__name__)


class SalaryService:
    """工资计算服务（幂等性设计）"""

    TAX_RATES = [
        (3000, 0.03),
        (12000, 0.10),
        (25000, 0.20),
        (35000, 0.25),
        (55000, 0.30),
        (80000, 0.35),
        (float('inf'), 0.45),
    ]

    DEFAULT_PERFORMANCE_RATIO = 1.0

    def calculate_tax(self, taxable_amount: float) -> float:
        """计算个人所得税（简化版）"""
        if taxable_amount <= 0:
            return 0
        taxable = taxable_amount - 5000
        if taxable <= 0:
            return 0

        tax = 0
        prev_limit = 0
        for limit, rate in self.TAX_RATES:
            if taxable > prev_limit:
                tier = min(taxable, limit) - prev_limit
                tax += tier * rate
                prev_limit = limit
            else:
                break
        return round(tax, 2)

    def calculate_monthly_salary(
        self,
        user_id: str,
        work_month: str,
        travel_allowance: float = 0,
        other_allowance: float = 0
    ) -> Dict[str, Any]:
        """计算指定员工某月工资"""
        db = SessionLocal()
        try:
            employee = db.query(Employee).filter(
                Employee.feishu_user_id == user_id
            ).first()

            if not employee:
                logger.warning(f"员工不存在: {user_id}")
                return {"status": "error", "msg": f"员工不存在: {user_id}"}

            attendance = db.query(AttendanceSummary).filter(
                AttendanceSummary.user_id == user_id,
                AttendanceSummary.work_month == work_month
            ).first()

            base_salary = float(employee.base_salary or 0)
            performance_ratio = float(employee.performance_ratio or 1.0)
            attendance_deduction = float(attendance.deduction_amount or 0) if attendance else 0
            performance_amount = base_salary * performance_ratio

            gross_salary = (
                base_salary
                + performance_amount
                + travel_allowance
                + other_allowance
                - attendance_deduction
            )

            tax_amount = self.calculate_tax(gross_salary)
            net_salary = gross_salary - tax_amount

            logger.info(f"计算工资: {employee.name} {work_month}, 实发: {net_salary}")

            return {
                "status": "success",
                "user_id": user_id,
                "name": employee.name,
                "work_month": work_month,
                "base_salary": round(base_salary, 2),
                "performance_amount": round(performance_amount, 2),
                "attendance_deduction": round(attendance_deduction, 2),
                "travel_allowance": round(travel_allowance, 2),
                "other_allowance": round(other_allowance, 2),
                "gross_salary": round(gross_salary, 2),
                "tax_amount": round(tax_amount, 2),
                "net_salary": round(net_salary, 2),
            }
        except Exception as e:
            logger.error(f"计算工资异常: {user_id}, {work_month}, error: {e}")
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

    def batch_calculate(self, work_month: str) -> Dict[str, Any]:
        """批量计算所有员工工资（幂等：重复计算会覆盖）"""
        db = SessionLocal()
        try:
            employees = db.query(Employee).all()
            results = []
            errors = []

            logger.info(f"开始批量计算 {work_month} 工资，共 {len(employees)} 名员工")

            for emp in employees:
                try:
                    result = self.calculate_monthly_salary(emp.feishu_user_id, work_month)
                    if result.get("status") == "success":
                        # 自动保存（幂等：存在则覆盖）
                        self.save_salary_record(result)
                        results.append(result)
                    else:
                        errors.append({"user_id": emp.feishu_user_id, "error": result.get("msg")})
                except Exception as e:
                    logger.error(f"计算工资失败: {emp.feishu_user_id}, error: {e}")
                    errors.append({"user_id": emp.feishu_user_id, "error": str(e)})

            logger.info(f"批量计算完成: 成功 {len(results)}, 失败 {len(errors)}")

            return {
                "status": "success",
                "work_month": work_month,
                "total": len(employees),
                "calculated": len(results),
                "errors": errors,
                "data": results,
            }
        finally:
            db.close()

    def save_salary_record(self, calculation_result: Dict[str, Any]) -> bool:
        """
        保存工资记录（幂等性：存在则覆盖更新，不存在则创建）
        """
        db = SessionLocal()
        try:
            existing = db.query(SalaryRecord).filter(
                SalaryRecord.user_id == calculation_result["user_id"],
                SalaryRecord.work_month == calculation_result["work_month"]
            ).first()

            if existing:
                logger.info(f"更新工资记录: {calculation_result['user_id']} {calculation_result['work_month']}")
                existing.base_salary = calculation_result.get("base_salary", 0)
                existing.performance_amount = calculation_result.get("performance_amount", 0)
                existing.attendance_deduction = calculation_result.get("attendance_deduction", 0)
                existing.travel_allowance = calculation_result.get("travel_allowance", 0)
                existing.other_allowance = calculation_result.get("other_allowance", 0)
                existing.tax_amount = calculation_result.get("tax_amount", 0)
                existing.net_salary = calculation_result.get("net_salary", 0)
            else:
                logger.info(f"创建工资记录: {calculation_result['user_id']} {calculation_result['work_month']}")
                record = SalaryRecord(
                    user_id=calculation_result["user_id"],
                    work_month=calculation_result["work_month"],
                    base_salary=calculation_result.get("base_salary", 0),
                    performance_amount=calculation_result.get("performance_amount", 0),
                    attendance_deduction=calculation_result.get("attendance_deduction", 0),
                    travel_allowance=calculation_result.get("travel_allowance", 0),
                    other_allowance=calculation_result.get("other_allowance", 0),
                    tax_amount=calculation_result.get("tax_amount", 0),
                    net_salary=calculation_result.get("net_salary", 0),
                )
                db.add(record)

            db.commit()
            return True
        except Exception as e:
            logger.error(f"保存工资记录失败: {e}")
            db.rollback()
            return False
        finally:
            db.close()

    def get_salary_report(self, work_month: str) -> List[Dict[str, Any]]:
        """获取工资报表"""
        db = SessionLocal()
        try:
            results = db.query(
                SalaryRecord, Employee
            ).join(
                Employee, SalaryRecord.user_id == Employee.feishu_user_id
            ).filter(
                SalaryRecord.work_month == work_month
            ).all()

            return [
                {
                    "user_id": s.user_id,
                    "name": e.name,
                    "department": e.department,
                    "base_salary": float(s.base_salary or 0),
                    "performance_amount": float(s.performance_amount or 0),
                    "attendance_deduction": float(s.attendance_deduction or 0),
                    "travel_allowance": float(s.travel_allowance or 0),
                    "other_allowance": float(s.other_allowance or 0),
                    "tax_amount": float(s.tax_amount or 0),
                    "net_salary": float(s.net_salary or 0),
                    "confirmed": s.confirmed == 1,
                    "sent": s.sent_at is not None,
                    "work_month": s.work_month,
                }
                for s, e in results
            ]
        finally:
            db.close()

    def confirm_salary(self, user_ids: List[str], work_month: str) -> int:
        """确认工资记录"""
        db = SessionLocal()
        updated = 0
        try:
            for uid in user_ids:
                record = db.query(SalaryRecord).filter(
                    SalaryRecord.user_id == uid,
                    SalaryRecord.work_month == work_month
                ).first()
                if record:
                    record.confirmed = 1
                    record.confirmed_at = datetime.utcnow()
                    updated += 1
                    logger.info(f"工资确认: {uid} {work_month}")
            db.commit()
            return updated
        finally:
            db.close()