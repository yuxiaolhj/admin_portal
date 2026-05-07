import logging
from typing import Dict, Any, List, Optional

from services.feishu import FeishuClient

logger = logging.getLogger(__name__)


class LarkMessageService:
    """飞书消息推送服务（带日志）"""

    def __init__(self):
        self.feishu = FeishuClient()

    def build_salary_card(self, salary_data: Dict[str, Any]) -> Dict[str, Any]:
        """构建工资条消息卡片"""
        return {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {
                        "tag": "plain_text",
                        "content": f"💰 {salary_data['work_month']} 工资条"
                    },
                    "template": "blue"
                },
                "elements": [
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**姓名：** {salary_data['name']}"
                        }
                    },
                    {"tag": "hr"},
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**基本工资：** ¥{salary_data['base_salary']:,.2f}"
                        }
                    },
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**绩效工资：** ¥{salary_data['performance_amount']:,.2f}"
                        }
                    },
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**考勤扣款：** -¥{salary_data['attendance_deduction']:,.2f}"
                        }
                    },
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**差旅补贴：** +¥{salary_data['travel_allowance']:,.2f}"
                        }
                    },
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**其他补贴：** +¥{salary_data['other_allowance']:,.2f}"
                        }
                    },
                    {"tag": "hr"},
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**应发工资：** ¥{salary_data['gross_salary']:,.2f}"
                        }
                    },
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**代扣个税：** -¥{salary_data['tax_amount']:,.2f}"
                        }
                    },
                    {"tag": "hr"},
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**实发工资：** ¥{salary_data['net_salary']:,.2f}"
                        }
                    },
                    {"tag": "hr"},
                    {
                        "tag": "action",
                        "actions": [
                            {
                                "tag": "button",
                                "text": {
                                    "tag": "plain_text",
                                    "content": "✅ 确认无误"
                                },
                                "type": "primary",
                                "action_id": f"salary_confirm_{salary_data['user_id']}_{salary_data['work_month']}"
                            },
                            {
                                "tag": "button",
                                "text": {
                                    "tag": "plain_text",
                                    "content": "❓ 有疑问"
                                },
                                "type": "default",
                                "action_id": f"salary_question_{salary_data['user_id']}_{salary_data['work_month']}"
                            }
                        ]
                    },
                    {
                        "tag": "note",
                        "elements": [
                            {
                                "tag": "plain_text",
                                "content": "如有疑问，请联系行政部"
                            }
                        ]
                    }
                ]
            }
        }

    def build_attendance_card(self, attendance_data: Dict[str, Any]) -> Dict[str, Any]:
        """构建考勤确认消息卡片"""
        return {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {
                        "tag": "plain_text",
                        "content": f"📅 {attendance_data['work_month']} 考勤确认"
                    },
                    "template": "green" if attendance_data.get('abnormal_days', 0) == 0 else "orange"
                },
                "elements": [
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**姓名：** {attendance_data['name']}"
                        }
                    },
                    {"tag": "hr"},
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**正常出勤：** {attendance_data['normal_days']} 天"
                        }
                    },
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**迟到：** {attendance_data['late_days']} 天"
                        }
                    },
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**缺勤：** {attendance_data['absent_days']} 天"
                        }
                    },
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**请假：** {attendance_data['leave_days']} 天"
                        }
                    },
                    {"tag": "hr"},
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**考勤扣款：** ¥{attendance_data['deduction_amount']:,.2f}"
                        }
                    },
                    {"tag": "hr"},
                    {
                        "tag": "action",
                        "actions": [
                            {
                                "tag": "button",
                                "text": {
                                    "tag": "plain_text",
                                    "content": "✅ 确认考勤"
                                },
                                "type": "primary",
                                "action_id": f"attendance_confirm_{attendance_data['user_id']}_{attendance_data['work_month']}"
                            }
                        ]
                    }
                ]
            }
        }

    def build_contract_remind_card(self, contract_data: Dict[str, Any]) -> Dict[str, Any]:
        """构建合同到期提醒卡片"""
        return {
            "msg_type": "interactive",
            "card": {
                "header": {
                    "title": {
                        "tag": "plain_text",
                        "content": "⚠️ 合同到期提醒"
                    },
                    "template": "orange"
                },
                "elements": [
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**合同名称：** {contract_data['name']}"
                        }
                    },
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**合同编号：** {contract_data['contract_no']}"
                        }
                    },
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**签约方：** {contract_data['party_b']}"
                        }
                    },
                    {"tag": "hr"},
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**到期日期：** {contract_data['end_date']}"
                        }
                    },
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**剩余天数：** {contract_data['days_until_expiry']} 天"
                        }
                    },
                    {"tag": "hr"},
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**经办人：** {contract_data.get('handler', '未指定')}"
                        }
                    },
                    {"tag": "hr"},
                    {
                        "tag": "action",
                        "actions": [
                            {
                                "tag": "button",
                                "text": {
                                    "tag": "plain_text",
                                    "content": "📋 查看详情"
                                },
                                "type": "primary",
                                "action_id": f"contract_view_{contract_data['id']}"
                            }
                        ]
                    }
                ]
            }
        }

    def send_message_to_user(self, user_id: str, content: Dict[str, Any]) -> Dict[str, Any]:
        """发送消息给指定用户"""
        token = self.feishu.get_tenant_access_token()
        if not token:
            logger.error(f"获取 Token 失败，无法发送消息给 {user_id}")
            return {"status": "error", "msg": "获取 Token 失败"}

        url = "https://open.feishu.cn/open-apis/im/v1/messages"
        params = {"receive_id_type": "open_id"}
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }
        payload = {
            "receive_id": user_id,
            "msg_type": content.get("msg_type", "text"),
            "content": content.get("card", {}) if content.get("msg_type") == "interactive" else str(content)
        }

        try:
            import requests
            resp = requests.post(url, params=params, headers=headers, json=payload, timeout=10)
            result = resp.json()
            if result.get("code") == 0:
                logger.info(f"发送消息成功: {user_id}")
                return {"status": "success", "message_id": result.get("data", {}).get("message_id")}
            logger.error(f"发送消息失败: {result.get('msg')}")
            return {"status": "error", "msg": result.get("msg", "发送失败")}
        except Exception as e:
            logger.error(f"发送消息异常: {user_id}, error: {e}")
            return {"status": "error", "msg": str(e)}

    def batch_send_salary(self, salary_list: List[Dict[str, Any]]) -> Dict[str, Any]:
        """批量发送工资条"""
        logger.info(f"开始批量发送工资条: {len(salary_list)} 人")
        success = 0
        failed = 0
        results = []

        for salary in salary_list:
            card = self.build_salary_card(salary)
            result = self.send_message_to_user(salary["user_id"], card)
            if result.get("status") == "success":
                success += 1
            else:
                failed += 1
            results.append({
                "user_id": salary["user_id"],
                "name": salary["name"],
                "result": result
            })

        logger.info(f"批量发送工资条完成: 成功 {success}, 失败 {failed}")

        return {
            "status": "success",
            "total": len(salary_list),
            "success": success,
            "failed": failed,
            "details": results
        }

    def batch_send_attendance(self, attendance_list: List[Dict[str, Any]]) -> Dict[str, Any]:
        """批量发送考勤确认"""
        logger.info(f"开始批量发送考勤确认: {len(attendance_list)} 人")
        success = 0
        failed = 0
        results = []

        for attendance in attendance_list:
            card = self.build_attendance_card(attendance)
            result = self.send_message_to_user(attendance["user_id"], card)
            if result.get("status") == "success":
                success += 1
            else:
                failed += 1
            results.append({
                "user_id": attendance["user_id"],
                "name": attendance["name"],
                "result": result
            })

        logger.info(f"批量发送考勤确认完成: 成功 {success}, 失败 {failed}")

        return {
            "status": "success",
            "total": len(attendance_list),
            "success": success,
            "failed": failed,
            "details": results
        }

    def send_contract_reminder(self, contract_data: Dict[str, Any], handler_user_id: str) -> Dict[str, Any]:
        """发送合同到期提醒给经办人"""
        logger.info(f"发送合同到期提醒: {contract_data['name']} -> {handler_user_id}")
        card = self.build_contract_remind_card(contract_data)
        return self.send_message_to_user(handler_user_id, card)

    def batch_send_contract_reminders(
        self,
        expiring_contracts: List[Dict[str, Any]],
        handler_user_ids: Dict[str, str]  # handler -> user_id
    ) -> Dict[str, Any]:
        """批量发送合同到期提醒"""
        logger.info(f"开始批量发送合同到期提醒: {len(expiring_contracts)} 份")
        success = 0
        failed = 0

        for contract in expiring_contracts:
            handler = contract.get("handler")
            user_id = handler_user_ids.get(handler) if handler else None
            if not user_id:
                logger.warning(f"未找到经办人用户ID: {handler}")
                failed += 1
                continue

            result = self.send_contract_reminder(contract, user_id)
            if result.get("status") == "success":
                success += 1
            else:
                failed += 1

        logger.info(f"批量发送合同到期提醒完成: 成功 {success}, 失败 {failed}")

        return {
            "status": "success",
            "total": len(expiring_contracts),
            "success": success,
            "failed": failed
        }