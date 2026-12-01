"""模板拆除领域服务：按强度标准送审的拆模申请与监理许可回执。

业务规则：
- 施工员对某浇筑部位的某一轮拆除发起「送审拆模申请」，必须选择本部位、仍有效
  （已确认且未失效）的试块报告，且强度达到放行阈值（默认 75%）；
- 同一部位同一轮拆除只允许一笔生效申请，重复送审只生效一次；
- 监理「受理」后进入办理中，办理结果为「出具许可回执」或「不予许可」；
- 依据报告在办理中被复测更正而失效时，未办结的申请不能再据失效结果办拆除，
  已执行的原许可保留原报告编号，仍可追溯原报告；
- 许可办理结果同步到检测报告待办；办不成时检测员从待办发起复测；
- 施工员可预定当班人手与时段，办理中可查询该时段是否还能保留，
  实际开工执行拆除时仍须核对当前许可依据；许可落空时释放人手或另约班次。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.test_report import parse_strength
from app.store import store

TEST_REPORT_MODULE = "test_report"
STRENGTH_THRESHOLD = 75.0
ACTIVE_STATUSES = ("待提交", "监理办理中", "已许可")
SLOT_BLOCKING_STATUSES = ("待提交", "监理办理中", "已许可", "已拆除")
DONE_STATUSES = ("已许可", "已拆除")


class FormworkService(BaseModuleService):
    MODULE = "formwork"
    ENTITY = "拆模申请"
    OPERATION_TERM = "送审拆模申请"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "申请编号", "拆除部位", "拆除轮次", "模板类型", "浇筑日期", "养护天数",
        "依据报告编号", "依据强度", "许可回执编号", "预定班次", "预定人数",
        "拆除结果", "许可阻塞原因", "登记编号", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["拆除部位", "浇筑日期"]
    STATUS_ORDER = [
        "草稿", "待提交", "监理办理中", "已许可", "不予许可",
        "已撤回", "已拆除", "已失效",
    ]
    ACTION_RULES = {
        "送审拆模申请": "待提交",
        "撤回申请": "已撤回",
        "监理受理": "监理办理中",
        "出具许可回执": "已许可",
        "不予许可": "不予许可",
        "执行拆除": "已拆除",
        "释放人手": None,
        "另约班次": None,
    }
    NEGATIVE_ACTIONS = ["撤回申请", "不予许可"]

    # -- 查询 ----------------------------------------------------------------
    def candidate_reports(self, location: str) -> list[dict[str, Any]]:
        """本部位仍有效、可用于送审的试块报告。"""
        return self._test_report_service().valid_reports_for_location(location)

    def slot_status(
        self,
        *,
        slot: str,
        location: str = "",
        self_id: int | None = None,
    ) -> dict[str, Any]:
        """查询某个当班时段是否已被其他生效申请占用。

        已撤回、不予许可、已释放人手的申请不再占用时段；已拆除的许可历史仍显示占用，
        因为该时段的人手与作业实际已经发生。
        """
        slot = (slot or "").strip()
        occupiers = [
            row for row in store.rows(self.MODULE)
            if str(row.get("预定班次", "")).strip() == slot
            and row.get("status") in SLOT_BLOCKING_STATUSES
            and not row.get("人手已释放")
            and (self_id is None or int(row.get("id", 0)) != self_id)
        ]
        same_location = [
            row for row in occupiers
            if not location or str(row.get("拆除部位", "")).strip() == location.strip()
        ]
        reference = same_location[0] if same_location else (occupiers[0] if occupiers else None)
        return {
            "预定班次": slot,
            "可保留": reference is None,
            "占用申请编号": reference.get("申请编号") if reference else None,
            "占用拆除部位": reference.get("拆除部位") if reference else None,
            "占用申请状态": reference.get("status") if reference else None,
        }

    def permit_basis(self, entry_id: int) -> dict[str, Any]:
        """执行拆除前核对当前许可依据：许可是否仍成立、引用报告是否仍有效。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"可拆除": False, "原因": f"拆模申请 {entry_id} 不存在或已归档"}
        report = self._find_report(entry.get("依据报告编号", ""))
        report_valid = self._test_report_service().is_valid_report(report)
        strength = parse_strength(
            report.get("强度百分比") if report is not None else entry.get("依据强度")
        )
        reasons: list[str] = []
        if entry.get("status") not in DONE_STATUSES:
            reasons.append("尚未取得监理拆模许可回执")
        if report is None:
            reasons.append("引用的试块报告不存在")
        elif not report_valid:
            reasons.append(f"依据报告 {report['报告编号']} 已失效，不能据失效结果办拆除")
        if strength is not None and strength < STRENGTH_THRESHOLD:
            reasons.append(f"依据强度 {strength:g}% 低于放行阈值 {STRENGTH_THRESHOLD:g}%")
        return {
            "可拆除": not reasons,
            "申请编号": entry.get("申请编号"),
            "当前状态": entry.get("status"),
            "许可回执编号": entry.get("许可回执编号"),
            "依据报告编号": entry.get("依据报告编号"),
            "依据强度": f"{strength:g}%" if strength is not None else "",
            "报告仍有效": report_valid,
            "原因": "；".join(reasons),
        }

    # -- 登记 ----------------------------------------------------------------
    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return None, missing
        rows = store.rows(self.MODULE)
        entry["申请编号"] = values.get("申请编号") or f"FWRM-{len(rows) + 1:04d}"
        entry["拆除轮次"] = values.get("拆除轮次") or "第1轮"
        entry.setdefault("模板类型", values.get("模板类型", ""))
        entry.setdefault("依据报告编号", "")
        entry["依据强度"] = ""
        entry["许可回执编号"] = ""
        entry["预定班次"] = values.get("预定班次", "")
        entry["预定人数"] = values.get("预定人数", "")
        entry["人手已释放"] = False
        entry["许可阻塞原因"] = ""
        entry["status"] = "草稿"
        entry["pending"] = True
        return entry, []

    # -- 动作 ----------------------------------------------------------------
    def run_action(
        self,
        entry_id: int,
        action: str,
        params: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        params = params or {}
        if action in ("出具许可回执", "不予许可", "执行拆除"):
            # 许可办理结果要同步检测报告待办；执行拆除要复核报告有效性。
            with store.edit_multi((self.MODULE, TEST_REPORT_MODULE)):
                return self._dispatch(entry_id, action, params)
        with store.edit(self.MODULE):
            return self._dispatch(entry_id, action, params)

    def _dispatch(
        self,
        entry_id: int,
        action: str,
        params: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        handlers = {
            "送审拆模申请": self._submit,
            "撤回申请": self._withdraw,
            "监理受理": self._accept,
            "出具许可回执": self._grant,
            "不予许可": self._refuse,
            "执行拆除": self._execute,
            "释放人手": self._release_crew,
            "另约班次": self._reschedule,
        }
        return handlers[action](entry, params)

    # -- 各动作 --------------------------------------------------------------
    def _submit(self, entry: dict[str, Any], params: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        status = entry.get("status")
        current_ref = str(entry.get("依据报告编号") or "").strip()
        current_report = self._find_report(current_ref) if current_ref else None
        basis_dead = bool(current_ref) and not self._test_report_service().is_valid_report(current_report)
        reopenable = ("草稿", "已撤回", "不予许可", "已失效")
        if status not in reopenable and not (status in ("待提交", "监理办理中") and basis_dead):
            if status in ("待提交", "监理办理中"):
                return None, (
                    f"申请 {entry['申请编号']} 正在办理且依据仍有效，不能重复送审；"
                    "如需更换依据请先撤回申请"
                )
            return None, f"申请当前为「{status}」，不能重复送审"
        report_ref = str(params.get("依据报告编号") or entry.get("依据报告编号") or "").strip()
        report = self._find_report(report_ref)
        report_service = self._test_report_service()
        if report is None:
            return None, "请选择本部位有效的试块报告后再送审"
        if not report_service.is_valid_report(report):
            return None, f"报告 {report_ref} 已失效，不能作为拆模许可依据"
        location = str(entry.get("拆除部位", "")).strip()
        if str(report.get("浇筑部位", "")).strip() != location:
            return None, (
                f"报告 {report_ref} 属于部位「{report.get('浇筑部位')}」，"
                f"与拆除部位「{location}」不一致，跨部位报告不予受理"
            )
        strength = parse_strength(report.get("强度百分比"))
        if strength is None:
            return None, f"报告 {report_ref} 缺少有效的强度百分比"
        if strength < STRENGTH_THRESHOLD:
            return None, (
                f"报告 {report_ref} 强度 {strength:g}% 未达放行阈值 "
                f"{STRENGTH_THRESHOLD:g}%，不予送审"
            )
        # 同一部位同一轮拆除重复提交只生效一次。
        duplicate = next(
            (
                row for row in store.rows(self.MODULE)
                if str(row.get("拆除部位", "")).strip() == location
                and str(row.get("拆除轮次", "")).strip() == str(entry.get("拆除轮次", "")).strip()
                and row.get("status") in ACTIVE_STATUSES
                and int(row.get("id", 0)) != int(entry.get("id", 0))
            ),
            None,
        )
        if duplicate is not None:
            return None, (
                f"部位「{location}」{entry.get('拆除轮次')}已有生效申请"
                f"（{duplicate.get('申请编号')}，状态：{duplicate.get('status')}），重复提交只生效一次"
            )
        entry["依据报告编号"] = report_ref
        entry["依据强度"] = f"{strength:g}%"
        entry["许可回执编号"] = ""
        entry["许可阻塞原因"] = ""
        entry["abnormal"] = False
        if params.get("预定班次"):
            entry["预定班次"] = str(params["预定班次"]).strip()
        if params.get("预定人数"):
            entry["预定人数"] = params["预定人数"]
        entry["status"] = "待提交"
        entry["pending"] = True
        reopened = "（原依据已失效，更换依据重新送审）" if basis_dead else ""
        return entry, (
            f"拆模申请 {entry['申请编号']} 已送审{reopened}，"
            f"等待监理受理（依据 {report_ref}，{strength:g}%）"
        )

    def _withdraw(self, entry: dict[str, Any], params: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") not in ("待提交", "监理办理中"):
            return None, f"申请当前为「{entry['status']}」，只有送审后、许可出具前可撤回"
        entry["status"] = "已撤回"
        entry["pending"] = False
        entry["abnormal"] = True
        entry["许可阻塞原因"] = ""
        return entry, f"拆模申请 {entry['申请编号']} 已撤回，可调整后重新送审"

    def _accept(self, entry: dict[str, Any], params: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") != "待提交":
            return None, f"申请当前为「{entry['status']}」，只有待提交的申请可受理"
        report = self._find_report(entry.get("依据报告编号", ""))
        if not self._test_report_service().is_valid_report(report):
            entry["许可阻塞原因"] = "依据报告已失效，须等待复测或更换有效报告"
            entry["abnormal"] = True
            return None, "依据报告已失效，申请无法受理，请等待复测结果或更换有效报告"
        entry["status"] = "监理办理中"
        entry["pending"] = True
        return entry, f"监理已受理拆模申请 {entry['申请编号']}，正在办理许可"

    def _grant(self, entry: dict[str, Any], params: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") != "监理办理中":
            return None, f"申请当前为「{entry['status']}」，监理办理中的申请才能出具许可"
        report = self._find_report(entry.get("依据报告编号", ""))
        report_service = self._test_report_service()
        if not report_service.is_valid_report(report):
            # 办理期间依据被复测推翻：未办结申请不能据失效结果办拆除。
            entry["许可阻塞原因"] = "依据报告在办理期间失效，本轮回执不能出具"
            entry["abnormal"] = True
            report_service.sync_permit_result(
                entry.get("依据报告编号", ""),
                granted=False,
                location=str(entry.get("拆除部位", "")),
            )
            return None, "依据报告已失效（复测更正），不能据失效结果出具许可，请改凭复测报告重新送审"
        strength = parse_strength(report.get("强度百分比"))
        if strength is None or strength < STRENGTH_THRESHOLD:
            return None, f"依据强度未达 {STRENGTH_THRESHOLD:g}% 放行标准，不能出具许可"
        count = sum(1 for row in store.rows(self.MODULE) if row.get("许可回执编号")) + 1
        entry["许可回执编号"] = f"XK-{count:04d}"
        entry["许可阻塞原因"] = ""
        entry["abnormal"] = False
        entry["status"] = "已许可"
        entry["pending"] = False
        report_service.sync_permit_result(
            entry["依据报告编号"], granted=True, location=str(entry.get("拆除部位", ""))
        )
        return entry, (
            f"拆模许可回执 {entry['许可回执编号']} 已出具（依据 {entry['依据报告编号']}，"
            f"{strength:g}%），办理结果已同步检测报告待办"
        )

    def _refuse(self, entry: dict[str, Any], params: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") != "监理办理中":
            return None, f"申请当前为「{entry['status']}」，监理办理中的申请才能给出办理结果"
        reason = str(params.get("原因") or "强度依据不满足放行标准").strip()
        entry["status"] = "不予许可"
        entry["pending"] = False
        entry["abnormal"] = True
        entry["许可阻塞原因"] = reason
        self._test_report_service().sync_permit_result(
            entry.get("依据报告编号", ""),
            granted=False,
            location=str(entry.get("拆除部位", "")),
        )
        return entry, (
            f"拆模申请 {entry['申请编号']} 不予许可（{reason}），"
            "检测报告待办已提示复测，施工员可释放人手或另约班次"
        )

    def _execute(self, entry: dict[str, Any], params: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        basis = self.permit_basis(int(entry["id"]))
        if not basis["可拆除"]:
            entry["abnormal"] = True
            return None, f"执行拆除被拦截：{basis['原因']}"
        entry["status"] = "已拆除"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["拆除结果"] = str(params.get("拆除结果") or "已按许可回执完成拆除").strip()
        # 已执行的原许可保留原报告编号，原报告仍可在检测报告中追溯。
        return entry, (
            f"已凭许可回执 {entry['许可回执编号']} 执行拆除，"
            f"许可依据 {entry['依据报告编号']}（{entry.get('依据强度')}）已留痕"
        )

    def _release_crew(self, entry: dict[str, Any], params: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if not entry.get("预定班次"):
            return None, "该申请没有预定当班时段，无需释放人手"
        if entry.get("status") == "已拆除":
            return None, "拆除已执行，当班人手已实际发生，不能释放"
        entry["人手已释放"] = True
        entry["预定人数"] = ""
        note = f"已释放 {entry['预定班次']} 预定人手"
        entry["附注"] = f"{entry.get('附注', '')} {note}".strip()
        return entry, f"{note}，时段 {entry['预定班次']} 已释放，可被其他申请领取"

    def _reschedule(self, entry: dict[str, Any], params: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        new_slot = str(params.get("预定班次") or "").strip()
        if not new_slot:
            return None, "请填写另约的当班时段"
        slot = self.slot_status(
            slot=new_slot,
            location=str(entry.get("拆除部位", "")),
            self_id=int(entry.get("id", 0)),
        )
        if not slot["可保留"]:
            return None, (
                f"时段 {new_slot} 已被申请 {slot['占用申请编号']}（{slot['占用申请状态']}）占用，"
                "无法另约到该时段"
            )
        old_slot = entry.get("预定班次", "")
        entry["预定班次"] = new_slot
        entry["人手已释放"] = False
        if params.get("预定人数"):
            entry["预定人数"] = params["预定人数"]
        entry["附注"] = f"{entry.get('附注', '')} 班次由 {old_slot} 另约为 {new_slot}".strip()
        return entry, f"已另约班次：{old_slot} → {new_slot}，实际开工仍需核对当前许可依据"

    # -- 内部辅助 ------------------------------------------------------------
    def _find_report(self, report_ref: str) -> dict[str, Any] | None:
        report_ref = (report_ref or "").strip()
        if not report_ref:
            return None
        matches = [
            row for row in store.rows(TEST_REPORT_MODULE)
            if str(row.get("报告编号", "")).strip() == report_ref
        ]
        if not matches:
            return None
        # 同号报告（如复测链）优先取仍有效的一份，避免误取已失效的历史结果。
        return next(
            (row for row in matches if self._test_report_service().is_valid_report(row)),
            matches[0],
        )

    @staticmethod
    def _test_report_service():
        from app.services.test_report import TestReportService

        return TestReportService()
