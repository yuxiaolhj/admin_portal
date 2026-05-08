from sqlalchemy import create_engine, Column, Integer, String, Date, DateTime, Numeric, Text, ForeignKey, Boolean
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime
import os

Base = declarative_base()


class Employee(Base):
    __tablename__ = "employees"

    id = Column(Integer, primary_key=True, index=True)
    feishu_user_id = Column(String(64), unique=True, index=True, nullable=False)
    name = Column(String(128), nullable=False)
    department = Column(String(128))
    employee_id = Column(String(64))
    numeric_user_id = Column(String(64))  # 飞书 numeric user_id，用于考勤API
    mobile = Column(String(32))
    base_salary = Column(Numeric(10, 2), default=0)
    performance_ratio = Column(Numeric(5, 2), default=1.0)
    bank_account = Column(String(64))
    created_at = Column(DateTime, default=datetime.utcnow)


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), index=True, nullable=False)
    work_date = Column(Date, nullable=False)
    checkin_time = Column(DateTime)
    checkout_time = Column(DateTime)
    status = Column(String(32))  # 保留字段，方便查看
    late_minutes = Column(Integer, default=0)
    absence_minutes = Column(Integer, default=0)
    # 请假相关信息
    leave_type = Column(String(32), default=None)  # 年假/病假/外勤/...
    is_morning_leave = Column(Boolean, default=False)  # 上午请假
    is_afternoon_leave = Column(Boolean, default=False)  # 下午请假
    # 半天状态
    morning_status = Column(String(32), default="normal")  # normal/late/absent/leave
    afternoon_status = Column(String(32), default="normal")  # normal/late/absent/leave
    # 补卡信息
    is_remedied_morning = Column(Boolean, default=False)  # 上班卡补卡
    is_remedied_afternoon = Column(Boolean, default=False)  # 下班卡补卡
    remarks = Column(Text)
    work_month = Column(String(7), index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AttendanceSummary(Base):
    __tablename__ = "attendance_summaries"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), index=True, nullable=False)
    work_month = Column(String(7), nullable=False)
    expected_work_days = Column(Numeric(5, 1), default=0)  # 应出勤工作日数
    normal_days = Column(Numeric(5, 1), default=0)  # 支持半天(0.5)
    late_days = Column(Integer, default=0)
    absent_days = Column(Integer, default=0)
    leave_days = Column(Numeric(5, 1), default=0)  # 支持半天(0.5)
    leave_types = Column(String(256), default="")  # 请假类型汇总，如"产假:15天,病假:2天"
    late_minutes_total = Column(Integer, default=0)
    deduction_amount = Column(Numeric(10, 2), default=0)
    confirmed = Column(Integer, default=0)
    confirmed_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)


class SalaryRecord(Base):
    __tablename__ = "salary_records"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(64), index=True, nullable=False)
    work_month = Column(String(7), nullable=False)
    base_salary = Column(Numeric(10, 2), default=0)
    performance_amount = Column(Numeric(10, 2), default=0)
    attendance_deduction = Column(Numeric(10, 2), default=0)
    travel_allowance = Column(Numeric(10, 2), default=0)
    other_allowance = Column(Numeric(10, 2), default=0)
    tax_amount = Column(Numeric(10, 2), default=0)
    net_salary = Column(Numeric(10, 2), default=0)
    confirmed = Column(Integer, default=0)
    confirmed_at = Column(DateTime)
    sent_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)


class Asset(Base):
    __tablename__ = "assets"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(64), unique=True, nullable=False)
    name = Column(String(256), nullable=False)
    category = Column(String(64))
    specification = Column(Text)
    purchase_date = Column(Date)
    purchase_amount = Column(Numeric(10, 2), default=0)
    depreciation_months = Column(Integer, default=60)
    current_value = Column(Numeric(10, 2), default=0)
    location = Column(String(128))
    custodian = Column(String(128))
    status = Column(String(32), default="normal")
    qr_code = Column(String(256))
    remarks = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AssetRepair(Base):
    __tablename__ = "asset_repairs"

    id = Column(Integer, primary_key=True, index=True)
    asset_id = Column(Integer, ForeignKey("assets.id"), nullable=False)
    report_user = Column(String(64))
    report_date = Column(DateTime, default=datetime.utcnow)
    description = Column(Text)
    status = Column(String(32), default="pending")
    handle_date = Column(DateTime)
    handle_result = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)


class Contract(Base):
    __tablename__ = "contracts"

    id = Column(Integer, primary_key=True, index=True)
    contract_no = Column(String(64), unique=True, nullable=False)
    name = Column(String(256), nullable=False)
    contract_type = Column(String(32))
    party_a = Column(String(256))
    party_b = Column(String(256))
    amount = Column(Numeric(12, 2), default=0)
    start_date = Column(Date)
    end_date = Column(Date)
    status = Column(String(32), default="normal")
    auto_remind_days = Column(Integer, default=30)
    file_url = Column(String(512))
    handler = Column(String(128))
    remarks = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://admin:password@localhost:5432/admin_portal")
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()