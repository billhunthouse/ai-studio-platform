"""文件视图 / 热点分析 API（对照代码分析手册 3.1 / 3.7）。只读。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import api_case_match, codeviews
from ..auth import project_scope
from ..db import get_db
from ..response import ok

router = APIRouter(prefix="/trace/codes")


@router.get("/files")
def files(repoId: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """目录树：源码文件清单（含方法数、测试文件标记）。"""
    return ok(codeviews.file_tree(pid, repoId))


@router.get("/file")
def file_detail(repoId: str, path: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """单个文件：源码行、方法区间与测试标记、依赖关系、引用它的测试文件。"""
    return ok(codeviews.file_detail(pid, repoId, path))


@router.get("/graph")
def graph(repoId: str, limit: int = 600, pid: str = Depends(project_scope),
          db: Session = Depends(get_db)) -> dict[str, Any]:
    """星图：函数级节点与调用边（超限裁剪，入口与高被调优先保留）。"""
    return ok(codeviews.graph_view(pid, repoId, limit=max(50, min(limit, 2000)), db=db))


@router.get("/modules")
def modules(repoId: str, depth: int = 1, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """模块依赖：目录聚合 + 循环依赖。"""
    return ok(codeviews.module_deps(pid, repoId, depth=depth))


@router.get("/cases-compare")
def cases_compare(repoId: str = "", pid: str = Depends(project_scope),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    """接口用例对照：代码接口与平台 API 用例的覆盖/缺口/悬空引用。"""
    return ok(api_case_match.compare(pid, repoId, db))


@router.get("/hotspots")
def hotspots(repoId: str, commits: int = 500, pid: str = Depends(project_scope),
             db: Session = Depends(get_db)) -> dict[str, Any]:
    """热点：改动×依赖象限、最多被调/调用最多/最长函数、改动最频繁、疑似无用、入口函数。"""
    return ok(codeviews.hotspots(pid, repoId, commits=commits, db=db))
