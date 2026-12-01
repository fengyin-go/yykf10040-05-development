# 施工作业日志台

施工员、监理和项目经理协同填报每日作业日志、核对工序验收、追踪材料进场与设备调度。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 作业日志 | `daily_log` | 日志 | 施工日期、施工部位、作业内容 |
| 材料进场 | `material_in` | 材料进场 | 材料名称、规格型号、进场数量 |
| 设备调度 | `equipment` | 设备 | 设备名称、设备型号、调度时间 |
| 工序验收 | `inspection` | 工序验收 | 工序名称、验收日期、验收结果 |
| 安全检查 | `safety` | 安全检查 | 检查日期、检查部位、隐患描述 |
| 班组登记 | `worker` | 班组 | 班组名称、值班日期、出勤人数 |
| 砼浇筑记录 | `concrete` | 砼浇筑 | 浇筑部位、浇筑方量、配合比编号 |
| 钢筋验收 | `rebar` | 钢筋验收 | 验收部位、规格等级、绑扎间距 |
| 模板拆除 | `formwork` | 拆模申请 | 拆除部位、拆除轮次、依据报告编号、许可回执编号、预定班次 |
| 检测报告 | `test_report` | 检测报告 | 报告编号、浇筑部位、试块编号、强度百分比、是否有效 |
| 变更签证 | `change_order` | 变更签证 | 变更内容、变更原因、工程量增减 |
| 气象观测 | `weather_log` | 气象观测 | 观测时间、温度读数、风速等级 |
| 余料退场 | `material_out` | 余料退场 | 材料名称、退场数量、退场原因 |
| 节点计划 | `milestone` | 节点计划 | 节点名称、计划日期、实际日期 |
| 现场影像 | `photo_log` | 现场影像 | 拍摄日期、拍摄部位、影像描述 |
| 分包管理 | `subcontractor` | 分包管理 | 分包单位、承包范围、进场日期 |
| 工器具领用 | `tooling` | 工器具 | 工具名称、规格型号、领用数量 |
| 止水节点 | `water_stop` | 止水节点 | 节点部位、止水材料、施工日期 |
| 整改记录 | `rectify` | 整改记录 | 整改事项、责任班组、整改期限 |
| 竣工移交 | `completion` | 竣工移交 | 移交项目、移交日期、接收单位 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
- 动作需要参数（如选择报告、填写班次）时，POST body 用 `{ action, params }`，无参动作 `params` 可省略。
- 跨模块写操作（许可结果同步检测报告待办、复测联动在办申请）走 `store.edit_multi` 单事务，
  任一环节失败整体不提交，避免部分写入。

## 拆模许可工作流（formwork × test_report）

模板拆除不再只有养护/拆除登记，而是「按强度标准送审 → 监理许可回执 → 执行拆除」的完整闭环，
放行强度阈值为 75%。

### 状态与动作

- 拆模申请（formwork）：`草稿 → 待提交 → 监理办理中 → 已许可 → 已拆除`，
  分支 `已撤回 / 不予许可 / 已失效`。动作：送审拆模申请、撤回申请、监理受理、
  出具许可回执、不予许可、执行拆除、释放人手、另约班次。
- 检测报告（test_report）：`草稿 → 待确认 → 已确认`，分支 `复测中 / 已失效 / 已撤回`。
  动作：提交报告、提交确认、撤回记录、发起复测、复测结果登记。

### 领域规则

1. 送审只接受**同一浇筑部位、仍有效**（已确认且未失效）的试块报告，强度须 ≥ 75%；
   隔壁部位即便同号试块达到 90% 也不能跨部位送审，74.9% 与 75% 按数值严格比较。
2. **同一部位同一轮拆除重复提交只生效一次**，第二笔在受理前会被拦截。
3. 「发起复测」把原报告置为已失效并生成一份复测中报告；办理中的申请不能再据失效结果
   出具许可，可凭复测后的有效报告在原申请上更换依据重新送审，无需另起一笔。
4. 复测仍低于放行标准时本轮许可办不成；已执行的原许可保留原报告编号与回执编号，
   `GET /api/formwork/{id}/permit-basis` 可随时追溯实际许可依据。
5. 许可出具/不予许可的办理结果同步到检测报告待办（`pending`），办不成时检测员从待办发复测，
   施工员用「释放人手」或「另约班次」处理预定的当班时段。
6. 当班时段查询 `GET /api/formwork/slot-status` 排除已撤回/不予许可/已释放人手的申请，
   已拆除历史仍显示占用；实际开工仍以执行前的许可依据核对为准。

### 专用查询接口（路由先于通配资源路由注册）

- `GET /api/formwork/candidate-reports?location=S3`：本部位仍有效、可送审的报告。
- `GET /api/formwork/slot-status?slot=...&location=...&entry_id=...`：当班时段是否可保留。
- `GET /api/formwork/{id}/permit-basis`：执行拆除前核对当前许可与原报告有效性。
