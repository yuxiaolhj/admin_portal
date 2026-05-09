import os
import time
import logging
import requests
from datetime import datetime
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
        """
        获取用户列表，同时获取 open_id 和 user_id（数字ID）
        user_id_type=open_id 表示返回 open_id
        需要另外获取 user_id 用于考勤API
        """
        result = self._request("GET", "/contact/v3/users?user_id_type=open_id&page_size=50")
        if result and result.get("code") == 0:
            users = result.get("data", {}).get("items", [])
            logger.info(f"获取员工列表: {len(users)} 人")
            # 同时请求获取 user_id（数字ID）
            if users:
                user_id_result = self._request("GET", "/contact/v3/users?user_id_type=user_id&page_size=50")
                if user_id_result and user_id_result.get("code") == 0:
                    user_id_items = user_id_result.get("data", {}).get("items", [])
                    # 建立 open_id -> user_id 映射
                    open_id_to_user_id = {u.get("open_id"): u.get("user_id") for u in user_id_items}
                    for user in users:
                        user["user_id_numeric"] = open_id_to_user_id.get(user.get("open_id"))
            return users
        logger.warning("获取员工列表失败")
        return []

    def get_attendance_records(
        self,
        start_date: str,
        end_date: str,
        user_ids: List[str] = None
    ) -> List[Dict[str, Any]]:
        """
        获取考勤打卡结果（班次+打卡时间）
        日期格式: yyyyMMdd (如 20260401)
        employee_type=employee_id 用员工工号查询
        """
        start_dt = datetime.strptime(start_date, '%Y-%m-%d')
        end_dt = datetime.strptime(end_date, '%Y-%m-%d')

        check_date_from = int(start_dt.strftime('%Y%m%d'))
        check_date_to = int(end_dt.strftime('%Y%m%d'))

        body = {
            'check_date_from': check_date_from,
            'check_date_to': check_date_to
        }
        if user_ids:
            body['user_ids'] = user_ids

        result = self._request(
            'POST',
            '/attendance/v1/user_tasks/query?employee_type=employee_id',
            json=body
        )
        if result and result.get('code') == 0:
            records = result.get('data', {}).get('user_task_results', [])
            logger.info(f"获取考勤记录: {len(records)} 条")
            return records
        logger.warning("获取考勤记录失败")
        return []

    def get_leave_approvals(
        self,
        start_date: str,
        end_date: str,
        user_ids: List[str] = None
    ) -> List[Dict[str, Any]]:
        """
        获取请假审批记录（已通过的）
        """
        start_dt = datetime.strptime(start_date, '%Y-%m-%d')
        end_dt = datetime.strptime(end_date, '%Y-%m-%d')

        check_date_from = int(start_dt.strftime('%Y%m%d'))
        check_date_to = int(end_dt.strftime('%Y%m%d'))

        body = {
            'check_date_from': check_date_from,
            'check_date_to': check_date_to
        }
        if user_ids:
            body['user_ids'] = user_ids

        result = self._request(
            'POST',
            '/attendance/v1/user_approvals/query?employee_type=employee_id',
            json=body
        )
        if result and result.get('code') == 0:
            approvals = result.get('data', {}).get('user_approvals', [])
            logger.info(f"获取请假审批: {len(approvals)} 条")
            return approvals
        return []

    def get_remedy_records(
        self,
        start_time: int,
        end_time: int,
        user_ids: List[str] = None
    ) -> List[Dict[str, Any]]:
        """
        获取补卡记录（已通过的 status=2）
        时间参数用时间戳（秒级）
        """
        body = {
            'check_time_from': start_time,
            'check_time_to': end_time,
            'status': 2
        }
        if user_ids:
            body['user_ids'] = user_ids

        result = self._request(
            'POST',
            '/attendance/v1/user_task_remedys/query?employee_type=employee_id',
            json=body
        )
        if result and result.get('code') == 0:
            remedies = result.get('data', {}).get('user_remedys', [])
            logger.info(f"获取补卡记录: {len(remedies)} 条")
            return remedies
        return []

    def get_approval_instance(self, instance_id: str) -> Optional[Dict[str, Any]]:
        """获取审批实例详情"""
        return self._request("GET", f"/approval/v4/instances/{instance_id}")

    def get_general_leave_approvals(
        self,
        start_date: str,
        end_date: str,
        user_ids: List[str] = None
    ) -> List[Dict[str, Any]]:
        """
        使用通用审批API获取请假审批记录
        能返回更准确的请假类型名称（年假/病假/外出/出差等）

        POST /approval/v4/instances/query
        """
        start_dt = datetime.strptime(start_date, '%Y-%m-%d')
        end_dt = datetime.strptime(end_date, '%Y-%m-%d')
        start_ts = int(start_dt.timestamp() * 1000)  # 毫秒
        end_ts = int(end_dt.timestamp() * 1000)

        body = {
            "start_time": start_ts,
            "end_time": end_ts,
            "instance_status": "2",  # 已通过
            "page_size": 100
        }
        if user_ids:
            body["user_ids"] = user_ids

        result = self._request(
            'POST',
            '/approval/v4/instances/query',
            json=body
        )
        if result and result.get('code') == 0:
            instances = result.get('data', {}).get('instances', [])
            logger.info(f"通用审批API获取审批记录: {len(instances)} 条")
            return instances
        logger.warning("获取通用审批记录失败")
        return []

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