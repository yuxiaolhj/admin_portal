import os
import time
import logging
import requests
from typing import Optional, Dict, Any, List

logger = logging.getLogger(__name__)


class FeishuClient:
    """飞书 API 客户端（带日志）"""

    def __init__(self, app_id: str = None, app_secret: str = None):
        self.app_id = app_id or os.getenv("APP_ID")
        self.app_secret = app_secret or os.getenv("APP_SECRET")
        self.base_url = "https://open.feishu.cn/open-apis"
        self._token: Optional[str] = None
        self._token_expires_at: Optional[float] = None

    def get_tenant_access_token(self) -> Optional[str]:
        """获取 tenant_access_token，缓存复用"""
        if self._token and self._token_expires_at:
            if time.time() < self._token_expires_at - 300:
                return self._token

        url = f"{self.base_url}/auth/v3/tenant_access_token/internal"
        payload = {"app_id": self.app_id, "app_secret": self.app_secret}

        try:
            response = requests.post(url, json=payload, timeout=10)
            response.raise_for_status()
            data = response.json()

            if data.get("code") == 0:
                self._token = data.get("tenant_access_token")
                self._token_expires_at = time.time() + 7200
                logger.info("获取飞书 Token 成功")
                return self._token
            else:
                logger.error(f"获取飞书 Token 失败: {data.get('msg')}")
                return None
        except Exception as e:
            logger.error(f"请求飞书 Token 异常: {e}")
            return None

    def _request(self, method: str, path: str, **kwargs) -> Optional[Dict[str, Any]]:
        """通用请求方法，自动注入 token"""
        token = self.get_tenant_access_token()
        if not token:
            logger.error(f"获取 Token 失败，无法请求 {method} {path}")
            return None

        url = f"{self.base_url}{path}"
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {token}"

        try:
            response = requests.request(method, url, headers=headers, timeout=30, **kwargs)
            response.raise_for_status()
            result = response.json()
            if result.get("code") != 0:
                logger.error(f"飞书 API 错误: {method} {path}, code={result.get('code')}, msg={result.get('msg')}")
            return result
        except Exception as e:
            logger.error(f"请求飞书 API 异常: {method} {path}, error: {e}")
            return None

    def get_employees(self) -> List[Dict[str, Any]]:
        """获取用户列表"""
        result = self._request("GET", "/contact/v3/users?user_id_type=open_id&page_size=50")
        if result and result.get("code") == 0:
            users = result.get("data", {}).get("items", [])
            logger.info(f"获取员工列表: {len(users)} 人")
            return users
        logger.warning("获取员工列表失败")
        return []

    def get_attendance_records(
        self,
        start_date: str,
        end_date: str,
        user_ids: List[str] = None
    ) -> List[Dict[str, Any]]:
        """拉取考勤打卡记录"""
        payload = {
            "start_date": start_date,
            "end_date": end_date,
            "user_ids": user_ids or [],
            "attributes": ["checkin_time", "checkout_time", "status", "location", "device"]
        }

        result = self._request("POST", "/attendance/v1/attendance/query", json=payload)
        if result and result.get("code") == 0:
            records = result.get("data", {}).get("attendance_records", [])
            logger.info(f"获取考勤记录: {len(records)} 条")
            return records
        logger.warning(f"获取考勤记录失败")
        return []

    def get_approval_instance(self, instance_id: str) -> Optional[Dict[str, Any]]:
        """获取审批实例详情"""
        return self._request("GET", f"/approval/v4/instances/{instance_id}")

    def send_message(self, receive_id: str, msg_type: str, content: Dict) -> Dict[str, Any]:
        """发送消息给用户"""
        token = self.get_tenant_access_token()
        if not token:
            return {"status": "error", "msg": "获取 Token 失败"}

        url = "https://open.feishu.cn/open-apis/im/v1/messages"
        params = {"receive_id_type": "open_id"}
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }
        payload = {
            "receive_id": receive_id,
            "msg_type": msg_type,
            "content": str(content) if msg_type == "text" else content
        }

        try:
            resp = requests.post(url, params=params, headers=headers, json=payload, timeout=10)
            result = resp.json()
            if result.get("code") == 0:
                logger.info(f"发送消息成功: {receive_id}")
                return {"status": "success", "message_id": result.get("data", {}).get("message_id")}
            else:
                logger.error(f"发送消息失败: {result.get('msg')}")
                return {"status": "error", "msg": result.get("msg")}
        except Exception as e:
            logger.error(f"发送消息异常: {e}")
            return {"status": "error", "msg": str(e)}