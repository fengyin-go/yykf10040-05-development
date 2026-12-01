"""检测报告领域服务。

检测报告是拆模许可的强度依据：
- 报告记录浇筑部位、试块编号与强度百分比，只有「已确认」且「有效」的报告可被送审；
- 「发起复测」会把原报告置为已失效，并按同部位/同试块编号生成一份复测报告（进入待确认）；
- 许可办理结果（出具/不予许可）会同步报告待办：许可出具后依据报告不再挂待办，
  申请被否或依据失效时，同部位仍有效报告回到待办，提醒检测员发起复测。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

FORMWORK_MODULE = "formwork"
STRENGTH_FIELD = "强度百分比"
VALID_FIELD = "有效"
RETEST_TAG = "复测"


def parse_strength(value: Any) -> float | None:
    """把 75、'75'、'75%'、'74.9%' 统一解析为数值百分比；无法解析返回 None。"""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().rstrip("%").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


class TestReportService(BaseModuleService):
    MODULE = "test_report"
    ENTITY = "检测报告"
    OPERATION_TERM = "提交报告"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "报告编号", "浇筑部位", "试块编号", "检测项目", STRENGTH_FIELD,
        "检测日期", VALID_FIELD, "复测原报告", "登记编号", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["报告编号", "浇筑部位", STRENGTH_FIELD]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "复测中", "已失效", "已撤回"]
    ACTION_RULES = {
        "提交报告": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "发起复测": "复测中",
        "复测结果登记": "已确认",
    }
    NEGATIVE_ACTIONS = ["撤回记录", "发起复测"]

    # -- 查询 ----------------------------------------------------------------
    def valid_reports_for_location(self, location: str) -> list[dict[str, Any]]:
        """同一浇筑部位、仍有效（已确认且未失效）的报告，按强度从高到低排列。"""
        location = (location or "").strip()
        rows = [
            row for row in store.rows(self.MODULE)
            if str(row.get("浇筑部位", "")).strip() == location
            and row.get("status") == "已确认"
            and row.get(VALID_FIELD) is not False
        ]
        return sorted(
            rows,
            key=lambda row: parse_strength(row.get(STRENGTH_FIELD)) or -1.0,
            reverse=True,
        )

    def find_report(self, report_id: int) -> dict[str, Any] | None:
        return store.find(self.MODULE, report_id)

    def is_valid_report(self, row: dict[str, Any] | None) -> bool:
        return (
            row is not None
            and row.get("status") == "已确认"
            and row.get(VALID_FIELD) is not False
        )

    # -- 登记 ----------------------------------------------------------------
    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return None, missing
        entry[VALID_FIELD] = True
        entry.setdefault("复测原报告", "")
        entry.setdefault("浇筑部位", "")
        entry.setdefault("试块编号", "")
        return entry, []

    # -- 动作 ----------------------------------------------------------------
    def run_action(
        self,
        entry_id: int,
        action: str,
        params: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        params = params or {}
        if action == "发起复测":
            # 同时写 test_report（原报告失效 + 复测报告）与 formwork（挂着该报告的申请）。
            with store.edit_multi((self.MODULE, FORMWORK_MODULE)):
                return self._start_retest(entry_id, params)
        with store.edit(self.MODULE):
            return self._run_simple_action(entry_id, action)

    def _run_simple_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if action == "复测结果登记":
            if entry.get("status") != "复测中":
                return None, "只有复测中的报告才能登记复测结果"
            entry[VALID_FIELD] = True
        elif action in ("提交报告", "提交确认"):
            if entry.get("status") == "复测中":
                return None, "复测报告须用「复测结果登记」确认，不能直接提交"
            if entry.get("status") in ("已失效", "已撤回"):
                return None, "已失效或已撤回的报告不能再次提交"
        elif action == "撤回记录":
            if entry.get("status") not in ("草稿", "待确认"):
                return None, "只有未确认的报告可以撤回"
        entry["status"] = target
        entry["pending"] = target not in ("已确认", "已失效", "已撤回")
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"

    def _start_retest(
        self,
        entry_id: int,
        params: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        original = store.find(self.MODULE, entry_id)
        if original is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if original.get("status") != "已确认" or original.get(VALID_FIELD) is not True:
            return None, "只有已确认且有效的报告才能发起复测"
        rows = store.rows(self.MODULE)
        next_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        retest = {
            "id": next_id,
            "报告编号": f"{original['报告编号']}-R",
            "浇筑部位": original.get("浇筑部位", ""),
            "试块编号": original.get("试块编号", ""),
            "检测项目": original.get("检测项目", "") or "同条件试块强度复测",
            STRENGTH_FIELD: params.get(STRENGTH_FIELD, ""),
            "检测日期": params.get("检测日期", ""),
            VALID_FIELD: False,
            "复测原报告": original["报告编号"],
            "登记编号": f"TEST-R{next_id:04d}",
            "负责人": params.get("负责人", original.get("负责人", "")),
            "附注": params.get("附注", f"对报告 {original['报告编号']} 的复测，待复测结果确认"),
            "status": "复测中",
            "pending": True,
            "abnormal": True,
        }
        rows.append(retest)
        original[VALID_FIELD] = False
        original["status"] = "已失效"
        original["pending"] = False
        original["abnormal"] = True
        original["附注"] = (
            f"{original.get('附注', '')} 已由复测报告 {retest['报告编号']} 更正，原结果失效"
        ).strip()

        # 仍挂在该失效报告上的拆模申请：监理办理中的申请不能再据失效结果办拆除。
        for application in store.rows(FORMWORK_MODULE):
            if application.get("依据报告编号") != original["报告编号"]:
                continue
            if application.get("status") in ("监理办理中", "待提交"):
                application["许可阻塞原因"] = "依据报告已失效，须等待复测或更换有效报告"
                application["abnormal"] = True

        return retest, f"原报告 {original['报告编号']} 已失效，复测报告 {retest['报告编号']} 已建待办"

    # -- 许可办理结果同步到检测报告待办 --------------------------------------
    def sync_permit_result(
        self,
        report_ref: str,
        *,
        granted: bool,
        location: str,
    ) -> None:
        """许可回执/不予许可后，更新相关报告的待办标记。"""
        rows = store.rows(self.MODULE)
        reference = next(
            (row for row in rows if row.get("报告编号") == report_ref), None
        )
        if granted:
            # 许可已出具：依据报告的待办随许可办结而清掉。
            if reference is not None:
                reference["pending"] = False
            return
        # 不予许可 / 本轮办不成：同部位仍有效的报告回到待办，提醒检测员安排复测。
        if reference is not None:
            reference["abnormal"] = True
        for row in rows:
            if (
                str(row.get("浇筑部位", "")).strip() == location
                and row.get("status") == "已确认"
                and row.get(VALID_FIELD) is not False
            ):
                row["pending"] = True
                row["待办提示"] = "拆模申请未获许可，请评估并发起复测"
