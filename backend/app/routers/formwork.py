"""模板拆除专用接口：送审候选报告、当班时段占用、许可依据核对。

通用登记/动作仍走资源路由 /api/formwork 与 /api/formwork/{id}/actions；
这里只提供动作之外的领域查询，路由必须先于通配的资源路由注册。
"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.schemas import ActionResult
from app.services import service_for
from app.services.formwork import FormworkService

router = APIRouter(prefix="/api/formwork", tags=["模板拆除"])


def formwork_service() -> FormworkService:
    service = service_for("formwork")
    assert isinstance(service, FormworkService)
    return service


@router.get("/candidate-reports", response_model=ActionResult)
def candidate_reports(location: str = Query(..., description="拆除部位（浇筑部位）")) -> ActionResult:
    """施工员送审时选择：同一浇筑部位、仍有效的试块报告。"""
    service = formwork_service()
    items = service.candidate_reports(location)
    if not items:
        return ActionResult(
            ok=False,
            message=f"部位「{location}」暂无仍有效的试块报告，不能送审",
            entry={"items": []},
        )
    return ActionResult(
        ok=True,
        message=f"部位「{location}」共有 {len(items)} 份有效报告可选",
        entry={"items": items},
    )


@router.get("/slot-status", response_model=ActionResult)
def slot_status(
    slot: str = Query(..., description="预定当班时段"),
    location: str = Query(default="", description="拆除部位，用于同区对照"),
    entry_id: int | None = Query(default=None, description="当前申请 id，查询时排除自身"),
) -> ActionResult:
    """查询下个班能否领走同一时段：是否已被其他生效申请占用。"""
    result = formwork_service().slot_status(slot=slot, location=location, self_id=entry_id)
    message = (
        f"时段 {slot} 可保留，可安排当班人手"
        if result["可保留"]
        else f"时段 {slot} 已被 {result['占用申请编号']}（{result['占用拆除部位']}，{result['占用申请状态']}）占用"
    )
    return ActionResult(ok=result["可保留"], message=message, entry=result)


@router.get("/{entry_id}/permit-basis", response_model=ActionResult)
def permit_basis(entry_id: int) -> ActionResult:
    """执行拆除前核对当前许可依据与原报告是否仍可追溯。"""
    result = formwork_service().permit_basis(entry_id)
    return ActionResult(ok=bool(result.get("可拆除")), message=result.get("原因", "许可依据有效"), entry=result)
