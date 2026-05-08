import os
import sys
import logging
import threading
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent))

from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from models import init_db, SessionLocal
from services import AttendanceService, SalaryService, AssetService, ContractService, LarkMessageService

# ========== 日志配置（带权限兜底）==========
def get_log_handler():
    """获取日志写入路径，权限不足时 fallback 到项目目录"""
    # 优先尝试 /var/log
    if os.access('/var/log', os.W_OK):
        log_path = '/var/log/admin_portal.log'
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        return logging.FileHandler(log_path, mode='a')
    # Fallback 到项目 logs 目录
    project_log_dir = Path(__file__).parent / 'logs'
    project_log_dir.mkdir(exist_ok=True)
    return logging.FileHandler(project_log_dir / 'admin_portal.log', mode='a')

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        get_log_handler()
    ]
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="飞书行政综合管理门户",
    version="1.0.0",
    description="考勤、工资、资产管理核心 API"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ========== 定时任务：合同到期提醒 ==========
def contract_reminder_task():
    """每天早上9点执行合同到期提醒"""
    logger.info("开始执行合同到期提醒任务")
    try:
        contract_service = ContractService()
        message_service = LarkMessageService()

        # 获取未来30天即将到期的合同
        expiring = contract_service.get_expiring_contracts(days=30)
        if not expiring:
            logger.info("没有即将到期的合同")
            return

        # TODO: 这里需要维护一个 handler -> feishu_user_id 的映射
        # 目前简化处理，仅记录日志
        logger.info(f"发现 {len(expiring)} 份即将到期的合同")

        # 如果有经办人映射，可以调用：
        # message_service.batch_send_contract_reminders(expiring, handler_user_ids)

    except Exception as e:
        logger.error(f"合同到期提醒任务异常: {e}")


def schedule_contract_reminder():
    """启动定时任务（简化版：每小时检查一次）"""
    def run():
        while True:
            import time
            from datetime import datetime
            now = datetime.now()
            # 如果是早上9点，执行提醒
            if now.hour == 9 and now.minute == 0:
                contract_reminder_task()
            # 每小时检查一次
            time.sleep(3600)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    logger.info("合同到期提醒定时任务已启动")


@app.on_event("startup")
def startup_event():
    init_db()
    logger.info("✅ 数据库表初始化完成")
    schedule_contract_reminder()
    logger.info("✅ 定时任务已启动")


# ========== 基础模型 ==========

class ConfirmRequest(BaseModel):
    user_ids: list[str]
    work_month: str


class AssetCreateRequest(BaseModel):
    name: str
    category: str
    purchase_date: str
    purchase_amount: float
    location: str = ""
    custodian: str = ""
    specification: str = ""
    depreciation_months: int = 60
    remarks: str = ""


class AssetUpdateRequest(BaseModel):
    name: str = None
    category: str = None
    location: str = None
    custodian: str = None
    status: str = None
    remarks: str = None


class AssetRepairRequest(BaseModel):
    report_user: str
    description: str


class ContractCreateRequest(BaseModel):
    name: str
    contract_type: str
    party_a: str
    party_b: str
    amount: float
    start_date: str
    end_date: str
    handler: str = ""
    file_url: str = ""
    remarks: str = ""
    auto_remind_days: int = 30


class ContractUpdateRequest(BaseModel):
    name: str = None
    contract_type: str = None
    party_a: str = None
    party_b: str = None
    amount: float = None
    start_date: str = None
    end_date: str = None
    handler: str = None
    file_url: str = None
    remarks: str = None
    auto_remind_days: int = None
    status: str = None


# ========== 基础接口 ==========

@app.get("/")
def root():
    return {"message": "飞书行政管理门户 API", "version": "1.0.0"}


@app.get("/health")
def health_check():
    return {"status": "healthy"}


# ========== 员工同步 ==========

@app.post("/sync/employees")
def sync_employees():
    service = AttendanceService()
    result = service.sync_employees()
    if result.get("status") == "error":
        raise HTTPException(status_code=500, detail=result.get("msg"))
    return result


@app.get("/employee")
def get_employee_list(keyword: str = Query(None)):
    """获取员工列表"""
    db = SessionLocal()
    try:
        from models import Employee
        query = db.query(Employee)
        if keyword:
            query = query.filter(
                (Employee.name.like(f"%{keyword}%"))
                | (Employee.department.like(f"%{keyword}%"))
                | (Employee.employee_id.like(f"%{keyword}%"))
            )
        employees = query.order_by(Employee.created_at.desc()).all()
        return {
            "status": "success",
            "total": len(employees),
            "data": [
                {
                    "user_id": e.feishu_user_id,
                    "name": e.name,
                    "department": e.department,
                    "employee_id": e.employee_id,
                    "base_salary": float(e.base_salary or 0),
                    "performance_ratio": float(e.performance_ratio or 1.0),
                }
                for e in employees
            ]
        }
    finally:
        db.close()


# ========== 考勤同步 ==========

@app.post("/sync/attendance/{work_month}")
def sync_attendance(work_month: str):
    if not len(work_month) == 7 or work_month[4] != "-":
        raise HTTPException(status_code=400, detail="work_month 格式应为 YYYY-MM")

    service = AttendanceService()
    result = service.sync_monthly_attendance(work_month)
    if result.get("status") == "error":
        raise HTTPException(status_code=500, detail=result.get("msg"))
    return result


@app.post("/calculate/{work_month}")
def calculate_summary(work_month: str):
    service = AttendanceService()
    result = service.calculate_monthly_summary(work_month)
    if result.get("status") == "error":
        raise HTTPException(status_code=500, detail=result.get("msg"))
    return result


# ========== 考勤报表 ==========

@app.get("/report/attendance/{work_month}")
def get_attendance_report(work_month: str):
    service = AttendanceService()
    data = service.get_monthly_report(work_month)
    return {"status": "success", "work_month": work_month, "total": len(data), "data": data}


@app.get("/report/attendance/{work_month}/excel")
def download_attendance_excel(work_month: str):
    """下载月度考勤Excel报表"""
    service = AttendanceService()
    filename = service.export_excel(work_month)
    if not filename:
        raise HTTPException(status_code=500, detail="导出失败")

    from fastapi.responses import FileResponse
    return FileResponse(
        filename,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"考勤报表_{work_month}.xlsx"
    )


@app.post("/report/confirm")
def confirm_attendance(req: ConfirmRequest):
    db = SessionLocal()
    try:
        from models import AttendanceSummary
        updated = 0
        for uid in req.user_ids:
            record = db.query(AttendanceSummary).filter(
                AttendanceSummary.user_id == uid,
                AttendanceSummary.work_month == req.work_month
            ).first()
            if record:
                record.confirmed = 1
                record.confirmed_at = datetime.utcnow()
                updated += 1
        db.commit()
        return {"status": "success", "updated": updated}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


# ========== 一键同步 ==========

@app.post("/workflow/monthly-sync/{work_month}")
def monthly_sync_workflow(work_month: str):
    service = AttendanceService()
    emp_result = service.sync_employees()
    att_result = service.sync_monthly_attendance(work_month)
    calc_result = service.calculate_monthly_summary(work_month)
    return {
        "status": "success",
        "work_month": work_month,
        "steps": {
            "sync_employees": emp_result,
            "sync_attendance": att_result,
            "calculate_summary": calc_result
        }
    }


# ========== 工资管理 ==========

@app.post("/salary/calculate/{work_month}")
def calculate_salary(work_month: str):
    """批量计算工资（幂等：自动覆盖更新）"""
    service = SalaryService()
    # batch_calculate 内部已经会自动保存，无需重复调用
    result = service.batch_calculate(work_month)
    return result


@app.post("/salary/calculate/{work_month}/single/{user_id}")
def calculate_single_salary(work_month: str, user_id: str):
    """计算单个员工工资"""
    service = SalaryService()
    result = service.calculate_monthly_salary(user_id, work_month)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("msg"))
    return result


@app.get("/salary/report/{work_month}")
def get_salary_report(work_month: str):
    """获取工资报表"""
    service = SalaryService()
    data = service.get_salary_report(work_month)
    return {"status": "success", "work_month": work_month, "total": len(data), "data": data}


@app.post("/salary/confirm")
def confirm_salary(req: ConfirmRequest):
    """确认工资"""
    service = SalaryService()
    updated = service.confirm_salary(req.user_ids, req.work_month)
    return {"status": "success", "updated": updated}


# ========== 资产管理 ==========

@app.post("/asset")
def create_asset(req: AssetCreateRequest):
    """创建资产"""
    service = AssetService()
    from datetime import date
    result = service.create_asset(
        name=req.name,
        category=req.category,
        purchase_date=date.fromisoformat(req.purchase_date),
        purchase_amount=req.purchase_amount,
        location=req.location,
        custodian=req.custodian,
        specification=req.specification,
        depreciation_months=req.depreciation_months,
        remarks=req.remarks,
    )
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("msg"))
    return result


@app.get("/asset")
def get_asset_list(
    status: str = Query(None),
    category: str = Query(None),
    keyword: str = Query(None),
):
    """获取资产列表"""
    service = AssetService()
    data = service.get_asset_list(status=status, category=category, keyword=keyword)
    return {"status": "success", "total": len(data), "data": data}


@app.get("/asset/{asset_id}")
def get_asset(asset_id: int):
    """获取单个资产"""
    service = AssetService()
    data = service.get_asset(asset_id)
    if not data:
        raise HTTPException(status_code=404, detail="资产不存在")
    return {"status": "success", "data": data}


@app.put("/asset/{asset_id}")
def update_asset(asset_id: int, req: AssetUpdateRequest):
    """更新资产"""
    service = AssetService()
    update_data = {k: v for k, v in req.model_dump().items() if v is not None}
    result = service.update_asset(asset_id, **update_data)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("msg"))
    return result


@app.post("/asset/{asset_id}/repair")
def report_asset_repair(asset_id: int, req: AssetRepairRequest):
    """报修资产"""
    service = AssetService()
    result = service.report_repair(asset_id, req.report_user, req.description)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("msg"))
    return result


@app.post("/asset/{asset_id}/checkin")
def confirm_asset_checkin(asset_id: int, user_id: str = Query(...)):
    """移动端确认资产盘点"""
    service = AssetService()
    result = service.confirm_checkin(asset_id, user_id)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("msg"))
    return result


@app.get("/asset/statistics")
def get_asset_statistics():
    """获取资产统计"""
    service = AssetService()
    return {"status": "success", "data": service.get_statistics()}


# ========== 合同管理 ==========

@app.post("/contract")
def create_contract(req: ContractCreateRequest):
    """创建合同"""
    service = ContractService()
    from datetime import date
    result = service.create_contract(
        name=req.name,
        contract_type=req.contract_type,
        party_a=req.party_a,
        party_b=req.party_b,
        amount=req.amount,
        start_date=date.fromisoformat(req.start_date),
        end_date=date.fromisoformat(req.end_date),
        handler=req.handler,
        file_url=req.file_url,
        remarks=req.remarks,
        auto_remind_days=req.auto_remind_days,
    )
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("msg"))
    return result


@app.get("/contract")
def get_contract_list(
    status: str = Query(None),
    contract_type: str = Query(None),
    keyword: str = Query(None),
):
    """获取合同列表"""
    service = ContractService()
    data = service.get_contract_list(status=status, contract_type=contract_type, keyword=keyword)
    return {"status": "success", "total": len(data), "data": data}


@app.get("/contract/{contract_id}")
def get_contract(contract_id: int):
    """获取合同详情"""
    service = ContractService()
    data = service.get_contract(contract_id)
    if not data:
        raise HTTPException(status_code=404, detail="合同不存在")
    return {"status": "success", "data": data}


@app.put("/contract/{contract_id}")
def update_contract(contract_id: int, req: ContractUpdateRequest):
    """更新合同"""
    service = ContractService()
    update_data = {k: v for k, v in req.model_dump().items() if v is not None}
    result = service.update_contract(contract_id, **update_data)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("msg"))
    return result


@app.post("/contract/{contract_id}/terminate")
def terminate_contract(contract_id: int, remarks: str = Query("")):
    """终止合同"""
    service = ContractService()
    result = service.terminate_contract(contract_id, remarks)
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("msg"))
    return result


@app.get("/contract/expiring")
def get_expiring_contracts(days: int = Query(30)):
    """获取即将到期的合同"""
    service = ContractService()
    data = service.get_expiring_contracts(days)
    return {"status": "success", "total": len(data), "data": data}


@app.get("/contract/statistics")
def get_contract_statistics():
    """获取合同统计"""
    service = ContractService()
    return {"status": "success", "data": service.get_statistics()}


# ========== 消息推送 ==========

@app.post("/message/salary/{work_month}")
def send_salary_messages(work_month: str):
    """发送工资条消息"""
    salary_service = SalaryService()
    message_service = LarkMessageService()

    salary_data = salary_service.get_salary_report(work_month)
    if not salary_data:
        return {"status": "success", "message": "没有工资数据需要发送"}

    result = message_service.batch_send_salary(salary_data)
    return result


@app.post("/message/attendance/{work_month}")
def send_attendance_messages(work_month: str):
    """发送考勤确认消息"""
    attendance_service = AttendanceService()
    message_service = LarkMessageService()

    attendance_data = attendance_service.get_monthly_report(work_month)
    if not attendance_data:
        return {"status": "success", "message": "没有考勤数据需要发送"}

    result = message_service.batch_send_attendance(attendance_data)
    return result


@app.post("/message/contract-reminder")
def send_contract_reminders():
    """手动触发合同到期提醒"""
    contract_service = ContractService()
    message_service = LarkMessageService()

    expiring = contract_service.get_expiring_contracts(days=30)
    if not expiring:
        return {"status": "success", "message": "没有即将到期的合同"}

    # TODO: 需要 handler -> feishu_user_id 映射才能发送
    return {
        "status": "success",
        "total": len(expiring),
        "message": "找到即将到期的合同，请配置 handler -> user_id 映射以发送提醒"
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)