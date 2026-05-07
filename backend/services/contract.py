import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, date, timedelta
from sqlalchemy.orm import Session

from models import Contract, SessionLocal

logger = logging.getLogger(__name__)


class ContractService:
    """合同管理服务"""

    STATUS_MAP = {
        "normal": "正常",
        "expiring": "即将到期",
        "expired": "已到期",
        "terminated": "已终止",
    }

    TYPE_MAP = {
        "labor": "劳动合同",
        "lease": "租赁合同",
        "purchase": "采购合同",
        "service": "服务合同",
        "other": "其他",
    }

    def generate_contract_no(self, contract_type: str = "CT") -> str:
        """生成合同编号"""
        today = datetime.now()
        year = today.strftime("%Y")
        month = today.strftime("%m")
        import random
        random_num = random.randint(100, 999)
        return f"{contract_type[:2].upper()}-{year}{month}-{random_num}"

    def update_contract_status(self, contract_id: int) -> None:
        """更新合同状态"""
        db = SessionLocal()
        try:
            contract = db.query(Contract).filter(Contract.id == contract_id).first()
            if not contract:
                return

            today = date.today()
            end_date = contract.end_date

            if contract.status == "terminated":
                return

            if end_date:
                days_until_expiry = (end_date - today).days

                if days_until_expiry < 0:
                    contract.status = "expired"
                elif days_until_expiry <= contract.auto_remind_days:
                    contract.status = "expiring"
                else:
                    contract.status = "normal"

            db.commit()
        except Exception as e:
            logger.error(f"更新合同状态失败: {contract_id}, error: {e}")
        finally:
            db.close()

    def create_contract(
        self,
        name: str,
        contract_type: str,
        party_a: str,
        party_b: str,
        amount: float,
        start_date: date,
        end_date: date,
        handler: str = "",
        file_url: str = "",
        remarks: str = "",
        auto_remind_days: int = 30,
    ) -> Dict[str, Any]:
        """创建新合同"""
        db = SessionLocal()
        try:
            contract_no = self.generate_contract_no(contract_type[:2].upper())

            contract = Contract(
                contract_no=contract_no,
                name=name,
                contract_type=contract_type,
                party_a=party_a,
                party_b=party_b,
                amount=amount,
                start_date=start_date,
                end_date=end_date,
                handler=handler,
                file_url=file_url,
                remarks=remarks,
                auto_remind_days=auto_remind_days,
                status="normal",
            )
            db.add(contract)
            db.commit()
            db.refresh(contract)

            logger.info(f"创建合同: {contract_no} {name}")

            return {
                "status": "success",
                "id": contract.id,
                "contract_no": contract.contract_no,
            }
        except Exception as e:
            logger.error(f"创建合同失败: {e}")
            db.rollback()
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

    def get_contract_list(
        self,
        status: Optional[str] = None,
        contract_type: Optional[str] = None,
        keyword: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """获取合同列表"""
        db = SessionLocal()
        try:
            # 先更新所有合同状态
            contracts = db.query(Contract).all()
            for c in contracts:
                self.update_contract_status(c.id)

            query = db.query(Contract)

            if status:
                query = query.filter(Contract.status == status)
            if contract_type:
                query = query.filter(Contract.contract_type == contract_type)
            if keyword:
                keyword_filter = f"%{keyword}%"
                query = query.filter(
                    (Contract.name.like(keyword_filter))
                    | (Contract.contract_no.like(keyword_filter))
                    | (Contract.party_a.like(keyword_filter))
                    | (Contract.party_b.like(keyword_filter))
                )

            contracts = query.order_by(Contract.end_date.asc()).all()

            logger.info(f"查询合同列表: 共 {len(contracts)} 条")

            return [
                {
                    "id": c.id,
                    "contract_no": c.contract_no,
                    "name": c.name,
                    "contract_type": c.contract_type,
                    "contract_type_text": self.TYPE_MAP.get(c.contract_type, c.contract_type),
                    "party_a": c.party_a,
                    "party_b": c.party_b,
                    "amount": float(c.amount or 0),
                    "start_date": c.start_date.isoformat() if c.start_date else None,
                    "end_date": c.end_date.isoformat() if c.end_date else None,
                    "status": c.status,
                    "status_text": self.STATUS_MAP.get(c.status, c.status),
                    "handler": c.handler,
                    "file_url": c.file_url,
                    "auto_remind_days": c.auto_remind_days,
                    "remarks": c.remarks,
                }
                for c in contracts
            ]
        finally:
            db.close()

    def get_contract(self, contract_id: int) -> Optional[Dict[str, Any]]:
        """获取合同详情"""
        db = SessionLocal()
        try:
            contract = db.query(Contract).filter(Contract.id == contract_id).first()
            if not contract:
                logger.warning(f"合同不存在: {contract_id}")
                return None

            self.update_contract_status(contract.id)
            db.refresh(contract)

            return {
                "id": contract.id,
                "contract_no": contract.contract_no,
                "name": contract.name,
                "contract_type": contract.contract_type,
                "contract_type_text": self.TYPE_MAP.get(contract.contract_type, contract.contract_type),
                "party_a": contract.party_a,
                "party_b": contract.party_b,
                "amount": float(contract.amount or 0),
                "start_date": contract.start_date.isoformat() if contract.start_date else None,
                "end_date": contract.end_date.isoformat() if contract.end_date else None,
                "status": contract.status,
                "status_text": self.STATUS_MAP.get(contract.status, contract.status),
                "handler": contract.handler,
                "file_url": contract.file_url,
                "auto_remind_days": contract.auto_remind_days,
                "remarks": contract.remarks,
            }
        finally:
            db.close()

    def update_contract(self, contract_id: int, **kwargs) -> Dict[str, Any]:
        """更新合同信息"""
        db = SessionLocal()
        try:
            contract = db.query(Contract).filter(Contract.id == contract_id).first()
            if not contract:
                logger.warning(f"合同不存在: {contract_id}")
                return {"status": "error", "msg": "合同不存在"}

            updatable_fields = [
                "name", "contract_type", "party_a", "party_b",
                "amount", "start_date", "end_date", "handler",
                "file_url", "remarks", "auto_remind_days", "status"
            ]
            for field in updatable_fields:
                if field in kwargs:
                    setattr(contract, field, kwargs[field])

            db.commit()
            self.update_contract_status(contract_id)
            logger.info(f"更新合同: {contract_id}")
            return {"status": "success", "id": contract_id}
        except Exception as e:
            logger.error(f"更新合同失败: {e}")
            db.rollback()
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

    def terminate_contract(self, contract_id: int, remarks: str = "") -> Dict[str, Any]:
        """终止合同"""
        result = self.update_contract(contract_id, status="terminated", remarks=remarks)
        logger.info(f"终止合同: {contract_id}")
        return result

    def get_expiring_contracts(self, days: int = 30) -> List[Dict[str, Any]]:
        """获取即将到期的合同"""
        db = SessionLocal()
        try:
            today = date.today()
            end_date_threshold = today + timedelta(days=days)

            contracts = db.query(Contract).filter(
                Contract.end_date <= end_date_threshold,
                Contract.end_date >= today,
                Contract.status != "terminated"
            ).order_by(Contract.end_date.asc()).all()

            logger.info(f"查询即将到期合同: {len(contracts)} 份")

            return [
                {
                    "id": c.id,
                    "contract_no": c.contract_no,
                    "name": c.name,
                    "party_b": c.party_b,
                    "end_date": c.end_date.isoformat() if c.end_date else None,
                    "days_until_expiry": (c.end_date - today).days,
                    "handler": c.handler,
                }
                for c in contracts
            ]
        finally:
            db.close()

    def get_statistics(self) -> Dict[str, Any]:
        """获取合同统计"""
        db = SessionLocal()
        try:
            today = date.today()
            end_date_threshold = today + timedelta(days=30)

            total = db.query(Contract).filter(Contract.status != "terminated").count()
            expiring = db.query(Contract).filter(
                Contract.end_date <= end_date_threshold,
                Contract.end_date >= today,
                Contract.status != "terminated"
            ).count()
            expired = db.query(Contract).filter(Contract.status == "expired").count()

            total_amount = db.query(Contract).filter(
                Contract.status != "terminated"
            ).with_entities(
                db.func.sum(Contract.amount)
            ).scalar() or 0

            return {
                "total": total,
                "expiring": expiring,
                "expired": expired,
                "total_amount": float(total_amount),
            }
        finally:
            db.close()