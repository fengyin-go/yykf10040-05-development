"""业务路由汇总：专用领域路由先注册，通用资源路由兜底。"""
from __future__ import annotations

from app.routers import formwork, resource

ROUTERS = [formwork, resource]
