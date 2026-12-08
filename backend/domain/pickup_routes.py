"""复核取件单 / 复标台叫片 / 交盒快照 / 抽查重跑的 HTTP 接口。

主路径遵循既有 /feeder-runs/{code}/... 约定；同时保留若干语义别名，
便于复核台、主管回看与外部抽查脚本按不同命名接入同一套幂等领域逻辑。
"""

from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import pickup
from domain.contracts import Code, SpotCheck

router = APIRouter(tags=["Review pickup and call list"])


# --------------------------------------------------------------------------- #
# 复核取件单（整批 200 片可查；一次索引查询返回全量有序项 + 前三片）
# --------------------------------------------------------------------------- #

@router.get("/feeder-runs/{code}/pickup")
@router.get("/feeder-runs/{code}/pickup-sheet")
@router.get("/feeder-runs/{code}/review-pickup")
@router.get("/review-pickups/{code}")
def read_pickup_sheet(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return pickup.sheet_payload(conn, code)


# --------------------------------------------------------------------------- #
# 复标台叫片：开场前只叫前三片，顺序遵循 清晰双张 -> 分界片 -> 清晰单张
# --------------------------------------------------------------------------- #

@router.get("/feeder-runs/{code}/call-list")
@router.get("/feeder-runs/{code}/calls")
@router.get("/call-lists/{code}")
def read_call_list(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return pickup.call_list_payload(conn, code)


# --------------------------------------------------------------------------- #
# 显式生成 / 重建取件单（幂等，重跑不新增项）
# --------------------------------------------------------------------------- #

@router.post("/feeder-runs/{code}/pickup/generate")
@router.post("/feeder-runs/{code}/triage")
def generate_pickup(code: Code, _user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return pickup.generate(conn, code)


# --------------------------------------------------------------------------- #
# 抽查重跑 / 登记恢复后的重算：自然键 upsert，不新增分数或取件项
# --------------------------------------------------------------------------- #

@router.post("/feeder-runs/{code}/spot-check")
@router.post("/feeder-runs/{code}/rerun")
@router.post("/feeder-runs/{code}/resort")
def spot_check(code: Code, body: SpotCheck | None = None,
               user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return pickup.spot_check(
            conn,
            code,
            feed_indices=body.feed_indices if body else None,
            sample_size=body.sample_size if body else None,
            actor=user["id"],
        )


# --------------------------------------------------------------------------- #
# 交盒回看快照：冻结当时的前三片与复标结果
# --------------------------------------------------------------------------- #

@router.get("/feeder-runs/{code}/handover")
@router.get("/feeder-runs/{code}/handover-snapshot")
@router.get("/feeder-runs/{code}/snapshot")
@router.get("/handover-snapshots/{code}")
def read_handover_snapshot(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return pickup.handover_snapshot(conn, code)
