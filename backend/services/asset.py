import os
import qrcode
import io
import base64
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, date
from sqlalchemy.orm import Session

from models import Asset, AssetRepair, SessionLocal

logger = logging.getLogger(__name__)

# 前端域名配置（用于二维码嵌入，支持环境变量覆盖）
FRONTEND_DOMAIN = os.getenv("FRONTEND_DOMAIN", "https://your-domain.com")


class AssetService:
    """资产管理服务"""

    STATUS_MAP = {
        "normal": "正常使用",
        "repair": "维修中",
        "scrapped": "已报废",
        "borrowed": "外借中",
    }

    def generate_asset_code(self, category: str = "ASSET") -> str:
        """生成唯一资产编码"""
        today = datetime.now().strftime("%Y%m%d")
        import random
        random_num = random.randint(1000, 9999)
        return f"{category[:4].upper()}-{today}-{random_num}"

    def generate_qr_code(self, asset_id: int, asset_code: str) -> str:
        """
        生成资产二维码（嵌入完整URL，支持移动端扫码访问）
        二维码内容：https://your-domain.com/asset/detail/{id}
        """
        # 移动端盘点页面URL
        detail_url = f"{FRONTEND_DOMAIN}/asset/detail/{asset_id}"

        qr = qrcode.QRCode(version=1, box_size=10, border=4)
        qr.add_data(detail_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")

        buffer = io.BytesIO()
        img.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode()

    def calculate_depreciation(
        self,
        purchase_amount: float,
        purchase_date: date,
        depreciation_months: int = 60
    ) -> float:
        """计算当前折旧值"""
        if depreciation_months <= 0 or purchase_amount <= 0:
            return 0

        now = datetime.now().date()
        months_used = (now.year - purchase_date.year) * 12 + (now.month - purchase_date.month)

        if months_used >= depreciation_months:
            return 0

        monthly_depreciation = purchase_amount / depreciation_months
        total_depreciation = monthly_depreciation * months_used
        current_value = purchase_amount - total_depreciation

        return round(max(0, current_value), 2)

    def create_asset(
        self,
        name: str,
        category: str,
        purchase_date: date,
        purchase_amount: float,
        location: str = "",
        custodian: str = "",
        specification: str = "",
        depreciation_months: int = 60,
        remarks: str = "",
    ) -> Dict[str, Any]:
        """创建新资产"""
        db = SessionLocal()
        try:
            code = self.generate_asset_code(category[:4].upper())
            current_value = self.calculate_depreciation(purchase_amount, purchase_date, depreciation_months)

            asset = Asset(
                code=code,
                name=name,
                category=category,
                specification=specification,
                purchase_date=purchase_date,
                purchase_amount=purchase_amount,
                depreciation_months=depreciation_months,
                current_value=current_value,
                location=location,
                custodian=custodian,
                status="normal",
                remarks=remarks,
            )
            db.add(asset)
            db.commit()
            db.refresh(asset)

            # 生成二维码（带完整URL）
            qr_code = self.generate_qr_code(asset.id, asset.code)
            asset.qr_code = qr_code
            db.commit()

            logger.info(f"创建资产: {code} {name}")

            return {
                "status": "success",
                "id": asset.id,
                "code": asset.code,
                "qr_code": qr_code,
            }
        except Exception as e:
            logger.error(f"创建资产失败: {e}")
            db.rollback()
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

    def get_asset_list(
        self,
        status: Optional[str] = None,
        category: Optional[str] = None,
        keyword: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """获取资产列表"""
        db = SessionLocal()
        try:
            query = db.query(Asset)

            if status:
                query = query.filter(Asset.status == status)
            if category:
                query = query.filter(Asset.category == category)
            if keyword:
                keyword_filter = f"%{keyword}%"
                query = query.filter(
                    (Asset.name.like(keyword_filter))
                    | (Asset.code.like(keyword_filter))
                    | (Asset.location.like(keyword_filter))
                )

            assets = query.order_by(Asset.created_at.desc()).all()

            logger.info(f"查询资产列表: 共 {len(assets)} 条")

            return [
                {
                    "id": a.id,
                    "code": a.code,
                    "name": a.name,
                    "category": a.category,
                    "specification": a.specification,
                    "purchase_date": a.purchase_date.isoformat() if a.purchase_date else None,
                    "purchase_amount": float(a.purchase_amount or 0),
                    "depreciation_months": a.depreciation_months,
                    "current_value": float(a.current_value or 0),
                    "location": a.location,
                    "custodian": a.custodian,
                    "status": a.status,
                    "status_text": self.STATUS_MAP.get(a.status, a.status),
                    "qr_code": a.qr_code,
                }
                for a in assets
            ]
        finally:
            db.close()

    def get_asset(self, asset_id: int) -> Optional[Dict[str, Any]]:
        """获取单个资产详情"""
        db = SessionLocal()
        try:
            asset = db.query(Asset).filter(Asset.id == asset_id).first()
            if not asset:
                logger.warning(f"资产不存在: {asset_id}")
                return None

            # 重新计算当前折旧值
            if asset.purchase_date and asset.purchase_amount:
                asset.current_value = self.calculate_depreciation(
                    float(asset.purchase_amount),
                    asset.purchase_date,
                    asset.depreciation_months
                )
                db.commit()

            return {
                "id": asset.id,
                "code": asset.code,
                "name": asset.name,
                "category": asset.category,
                "specification": asset.specification,
                "purchase_date": asset.purchase_date.isoformat() if asset.purchase_date else None,
                "purchase_amount": float(asset.purchase_amount or 0),
                "depreciation_months": asset.depreciation_months,
                "current_value": float(asset.current_value or 0),
                "location": asset.location,
                "custodian": asset.custodian,
                "status": asset.status,
                "status_text": self.STATUS_MAP.get(asset.status, asset.status),
                "qr_code": asset.qr_code,
                "remarks": asset.remarks,
            }
        finally:
            db.close()

    def update_asset(self, asset_id: int, **kwargs) -> Dict[str, Any]:
        """更新资产信息"""
        db = SessionLocal()
        try:
            asset = db.query(Asset).filter(Asset.id == asset_id).first()
            if not asset:
                logger.warning(f"资产不存在: {asset_id}")
                return {"status": "error", "msg": "资产不存在"}

            updatable_fields = [
                "name", "category", "specification", "location",
                "custodian", "status", "remarks", "depreciation_months"
            ]
            for field in updatable_fields:
                if field in kwargs:
                    setattr(asset, field, kwargs[field])

            # 如果更新了购置金额或日期，重新计算折旧
            if "purchase_amount" in kwargs or "purchase_date" in kwargs:
                asset.purchase_amount = kwargs.get("purchase_amount", asset.purchase_amount)
                asset.purchase_date = kwargs.get("purchase_date", asset.purchase_date)
                asset.current_value = self.calculate_depreciation(
                    float(asset.purchase_amount),
                    asset.purchase_date,
                    asset.depreciation_months
                )

            db.commit()
            logger.info(f"更新资产: {asset_id}")
            return {"status": "success", "id": asset_id}
        except Exception as e:
            logger.error(f"更新资产失败: {e}")
            db.rollback()
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

    def report_repair(self, asset_id: int, report_user: str, description: str) -> Dict[str, Any]:
        """提交报修申请"""
        db = SessionLocal()
        try:
            asset = db.query(Asset).filter(Asset.id == asset_id).first()
            if not asset:
                logger.warning(f"资产不存在: {asset_id}")
                return {"status": "error", "msg": "资产不存在"}

            asset.status = "repair"
            asset.updated_at = datetime.utcnow()

            repair = AssetRepair(
                asset_id=asset_id,
                report_user=report_user,
                description=description,
                status="pending",
            )
            db.add(repair)
            db.commit()

            logger.info(f"报修资产: {asset_id} by {report_user}")

            return {"status": "success", "repair_id": repair.id}
        except Exception as e:
            logger.error(f"报修失败: {e}")
            db.rollback()
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

    def confirm_checkin(self, asset_id: int, user_id: str) -> Dict[str, Any]:
        """移动端确认盘点（扫码后点击确认）"""
        db = SessionLocal()
        try:
            asset = db.query(Asset).filter(Asset.id == asset_id).first()
            if not asset:
                return {"status": "error", "msg": "资产不存在"}

            logger.info(f"资产盘点确认: {asset_id} by {user_id}")

            return {
                "status": "success",
                "message": f"资产 {asset.name} 盘点确认成功",
                "asset": {
                    "id": asset.id,
                    "code": asset.code,
                    "name": asset.name,
                    "location": asset.location,
                    "status": asset.status,
                    "status_text": self.STATUS_MAP.get(asset.status, asset.status),
                }
            }
        except Exception as e:
            logger.error(f"盘点确认失败: {e}")
            return {"status": "error", "msg": str(e)}
        finally:
            db.close()

    def get_statistics(self) -> Dict[str, Any]:
        """获取资产统计"""
        db = SessionLocal()
        try:
            total = db.query(Asset).count()
            normal = db.query(Asset).filter(Asset.status == "normal").count()
            repair = db.query(Asset).filter(Asset.status == "repair").count()
            scrapped = db.query(Asset).filter(Asset.status == "scrapped").count()

            total_value = db.query(Asset).with_entities(
                db.func.sum(Asset.purchase_amount)
            ).scalar() or 0
            current_value = db.query(Asset).with_entities(
                db.func.sum(Asset.current_value)
            ).scalar() or 0

            return {
                "total": total,
                "normal": normal,
                "repair": repair,
                "scrapped": scrapped,
                "total_value": float(total_value),
                "current_value": float(current_value),
                "total_depreciation": float(total_value) - float(current_value),
            }
        finally:
            db.close()